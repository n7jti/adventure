"""A small, standard-library-only BASIC interpreter targeting PDP-11 BASIC-PLUS.

It originated as a Microsoft BASIC interpreter, but Microsoft BASIC
compatibility is not a goal.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import re
import sys
import datetime
from collections import deque
from itertools import islice, product
from pathlib import Path
from typing import Callable, TextIO

try:
    from .syntax import (
        AstNode, PRECEDENCE, Token, expression_ast, lex, split_chain_arguments,
        split_csv, split_input_fields, split_statements, statement_ast,
    )
except ImportError:  # Supports direct execution: python interpreter/basic.py
    from syntax import (  # type: ignore
        AstNode, PRECEDENCE, Token, expression_ast, lex, split_chain_arguments,
        split_csv, split_input_fields, split_statements, statement_ast,
    )


def write_stream(stream: TextIO, text: str) -> None:
    """Write exactly what BASIC produced and flush interactive output."""
    stream.write(text)
    stream.flush()


def read_stream(stream: TextIO, prompt: str, output: TextIO) -> str:
    """Display a prompt on the selected output and read one input line.

    Python's built-in ``input`` always writes to the process-global stdout.
    That is unsuitable for redirected or embedded sessions, so the
    interpreter owns both sides of the operation explicitly.
    """
    write_stream(output, prompt)
    line = stream.readline()
    if line == "":
        raise EOFError
    return line.rstrip("\r\n")


def split_if_else(action: str) -> tuple[str, str]:
    depth = 0
    for match in re.finditer(r"\"[^\"]*\"|'[^']*'|\bIF\b|\bELSE\b", action, re.I):
        word = match.group().upper()
        if word == "IF":
            depth += 1
        elif word == "ELSE":
            if depth:
                depth -= 1
            else:
                return action[:match.start()], action[match.end():]
    return action, ""


def split_branch_statements(action: str) -> list[str]:
    parts = split_statements(action)
    for index, part in enumerate(parts):
        if re.match(r"^IF\b", part, re.I):
            return parts[:index] + [":".join(parts[index:])]
    return parts


def mask_quoted_text(text: str) -> str:
    """Replace quoted content so keyword scans only see BASIC syntax."""
    return re.sub(r"\"[^\"]*\"|'[^']*'", lambda match: "~" * len(match.group()), text)


class ChainTransfer(Exception):
    """Internal control transfer for CHAIN unwinding expression/function frames."""


class ExpressionParser:
    """Evaluate one tokenized BASIC expression.

    This is a small Pratt-style parser.  The ``minimum`` argument is the
    binding power of the expression being parsed; recursively asking for a
    higher minimum makes ordinary operators left-associative while the
    special case for ``^`` preserves BASIC's right-associative exponentiation.
    """

    def __init__(self, runtime: "BasicRuntime", tokens: list[Token]):
        self.runtime, self.tokens, self.pos = runtime, tokens, 0

    def peek(self, value: str | None = None) -> Token | None:
        if self.pos >= len(self.tokens):
            return None
        token = self.tokens[self.pos]
        return token if value is None or token.value == value else None

    def take(self, value: str | None = None) -> Token:
        token = self.peek(value)
        if token is None:
            expected = value or "token"
            raise SyntaxError("expected %s" % expected)
        self.pos += 1
        return token

    def parse(self, minimum: int = 0):
        left = self.prefix()
        while self.peek() and self.peek().value in PRECEDENCE:
            op = self.peek().value
            rank = PRECEDENCE[op]
            if rank < minimum:
                break
            self.take()
            right = self.parse(rank if op == "^" else rank + 1)
            left = self.apply(op, left, right)
        return left

    def prefix(self):
        token = self.take()
        if token.value in ("+", "-"):
            value = self.parse(7)
            return value if token.value == "+" else -value
        if token.value == "NOT":
            return ~int(self.runtime.number(self.parse(7)))
        if token.kind == "NUMBER":
            if token.value.endswith("%"):
                return int(token.value[:-1])
            return float(token.value)
        if token.kind == "STRING":
            return token.value
        if token.value == "(":
            value = self.parse()
            self.take(")")
            return value
        if token.kind == "IDENT":
            if self.peek("("):
                self.take("(")
                args = []
                if not self.peek(")"):
                    while True:
                        args.append(self.parse())
                        if not self.peek(","):
                            break
                        self.take(",")
                self.take(")")
                key = self.runtime.canon(token.value).rstrip("%$")
                if key in self.runtime.array_dims:
                    return self.runtime.get_array(token.value, args)
                return self.runtime.call(token.value, args)
            key = self.runtime.canon(token.value).rstrip("%$")
            if key in self.runtime.function_programs or key in self.runtime.functions:
                return self.runtime.call(token.value, [])
            return self.runtime.get(token.value)
        raise SyntaxError("unexpected token %s" % token.value)

    def apply(self, op: str, left, right):
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "/":
            a, b = self.runtime.number(left), self.runtime.number(right)
            if isinstance(left, int) and isinstance(right, int):
                return int(a / b)
            return a / b
        if op == "^":
            return self.runtime.number(left) ** self.runtime.number(right)
        if op in ("AND", "OR"):
            a, b = int(self.runtime.number(left)), int(self.runtime.number(right))
            return (a & b) if op == "AND" else (a | b)
        a, b = left, right
        result = {"=": a == b, "<>": a != b, "><": a != b,
                  "<": a < b, ">": a > b, "<=": a <= b, "=<": a <= b,
                  ">=": a >= b, "=>": a >= b}[op]
        return -1 if result else 0


class BasicRuntime:
    def __init__(self, output: Callable[[str], None] | None = None,
                 input_func: Callable[[str], str] | None = None,
                 stdin: TextIO | None = None, stdout: TextIO | None = None):
        stdout = stdout or sys.stdout
        stdin = stdin or sys.stdin
        self.stdin = stdin
        self.stdout = stdout
        self.output = output or (
            lambda text: write_stream(stdout, text.replace("\r", ""))
        )
        self.input = input_func or (lambda prompt: read_stream(stdin, prompt, stdout))
        self.rng = random.Random()
        self.base_dir = Path.cwd()
        self.source_name: str | None = None
        self.clock_seconds: int | None = None
        self.clock_date: datetime.date | None = None
        self.fixed_seed: int | None = None
        self.files: dict[int, TextIO] = {}
        self.file_names: dict[int, str] = {}
        self.file_modes: dict[int, str] = {}
        self.file_schemas: dict[int, list[str]] = {}
        self.file_snapshots: dict[int, dict[str, object]] = {}
        self.file_snapshot_overrides: dict[int, dict[str, object]] = {}
        self.file_print_columns: dict[int, int] = {}
        self.record_fields: dict[int, list[tuple[int, str]]] = {}
        self.record_buffers: dict[int, bytearray] = {}
        self.record_output_channels: set[int] = set()
        self.record_widths: dict[int, int] = {}
        self.record_field_sources: dict[str, int] = {}
        self.shared_state: dict[str, object] = {}
        self.program: dict[int, list[str]] = {}
        self.lines: list[int] = []
        self.data: list[object] = []
        self.breakpoints: set[int] = set()
        self.trace_sink = None
        self.trace_events = deque(maxlen=2000)
        self.trace_enabled = False
        self.trace_sequence = 0
        self._reset_execution_state()

    def _reset_execution_state(self):
        self.vars: dict[str, object] = {}
        self.record_field_sources.clear()
        self.arrays: dict[str, dict[tuple[int, ...], object]] = {}
        self.array_dims: dict[str, tuple[int, ...]] = {}
        self.data_pos = 0
        self.functions: dict[str, tuple[list[str], str]] = {}
        self.function_programs: dict[str, tuple[list[str], dict[int, list[str]]]] = {}
        self.last_random = 0.5
        self.print_column = 0
        self.pending_print_column: int | None = None
        self.pc = 0
        self.return_stack: list[tuple[int, int]] = []
        self.for_stack: list[dict[str, object]] = []
        self.stopped = False
        self.skip_line = False
        self.resume_index: int | None = None
        self.returning = False
        self.current_index = 0
        self.paused = False
        self.pause_reason = ""
        self.err = 0
        self.erl = 0
        self.error_handler: int | None = None
        self.error_resume: tuple[int, int] | None = None
        self.last_error_detail = ""
        self.chain_active = False
        self.chain_generation = 0
        self.in_function = False
        self.function_jump: int | None = None
        self.jump_generation = 0
        self.branch_resume_stack: list[dict[str, object]] = []
        self.active_if_return_target: tuple[int, int] | None = None
        self.branch_execution_active = False
        self.branch_error_resume = False
        self.chain_target_error = False

    def enable_trace(self, sink=None, limit: int = 2000) -> None:
        if isinstance(sink, int) and limit == 2000:
            limit, sink = sink, None
        self.trace_sink = sink
        self.trace_events = deque(maxlen=max(1, int(limit)))
        self.trace_enabled = True
        self.trace_sequence = 0

    def disable_trace(self) -> None:
        self.trace_enabled = False
        self.trace_sink = None

    def trace(self, event: str, **details) -> None:
        if not self.trace_enabled:
            return
        record = {
            "sequence": self.trace_sequence,
            "event": event,
            "line": self.location()[0],
            "statement": self.current_index,
        }
        record.update(details)
        self.trace_sequence += 1
        self.trace_events.append(record)
        if self.trace_sink is not None:
            self.trace_sink.write(json.dumps(record, sort_keys=True) + "\n")
            self.trace_sink.flush()

    @staticmethod
    def _json_value(value):
        if isinstance(value, dict):
            return {str(key): BasicRuntime._json_value(item)
                    for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [BasicRuntime._json_value(item) for item in value]
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return repr(value)

    def state_snapshot(self) -> dict:
        line, statement = self.location()
        return {
            "location": {
                "line": line,
                "statement": statement,
                "source": self.source_name,
                "source_lines": [self.lines[0], self.lines[-1]] if self.lines else [],
            },
            "variables": self._json_value(self.vars),
            "arrays": self._json_value(self.arrays),
            "array_dimensions": self._json_value(self.array_dims),
            "stacks": {
                "gosub": self._json_value(self.return_stack),
                "for": self._json_value(self.for_stack),
            },
            "errors": {
                "err": self.err,
                "erl": self.erl,
                "handler": self.error_handler,
                "resume": self._json_value(self.error_resume),
                "last_detail": self.last_error_detail,
            },
            "execution": {
                "paused": self.paused,
                "stopped": self.stopped,
                "in_function": self.in_function,
                "chain_generation": self.chain_generation,
                "jump_generation": self.jump_generation,
            },
            "files": {
                str(channel): {
                    "name": self.file_names.get(channel),
                    "mode": self.file_modes.get(channel),
                    "schema": self.file_schemas.get(channel, []),
                    "snapshot_loaded": channel in self.file_snapshots,
                }
                for channel in sorted(self.files)
            },
            "recent_trace": list(self.trace_events),
        }

    def write_state(self, path) -> None:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.state_snapshot(), handle, indent=2, sort_keys=True)
            handle.write("\n")

    @staticmethod
    def canon(name: str) -> str:
        return name.strip().upper()

    @staticmethod
    def number(value) -> float:
        if isinstance(value, str):
            return float(value.strip() or 0)
        return float(value)

    def get(self, name: str):
        if name.upper() == "RND":
            self.last_random = self.rng.random()
            return self.last_random
        if name.upper() == "ERR":
            return float(self.err)
        if name.upper() == "ERL":
            return float(self.erl)
        key = self.canon(name)
        if key not in self.vars:
            self.vars[key] = "" if name.endswith("$") else (0 if name.endswith("%") else 0.0)
        return self.vars[key]

    def set(self, name: str, value):
        if name.upper() in ("ERR", "ERL"):
            raise NameError("read-only system variable: %s" % name)
        key = self.canon(name)
        self.record_field_sources.pop(key, None)
        self.vars[key] = self.convert_value(key, value)

    def set_array_value(self, key: str, coords: tuple[int, ...], value):
        self.arrays[key][coords] = self.convert_value(key, value)
        for channel, schema in self.file_schemas.items():
            if channel in self.file_snapshot_overrides and any(
                    self.canon(name) == key for name in schema):
                self.file_snapshot_overrides.pop(channel, None)

    def convert_value(self, name: str, value):
        if name.endswith("$"):
            return str(value)
        if name.endswith("%"):
            return int(self.number(value))
        return self.number(value)

    def array_indexes(self, name: str, indexes: list) -> tuple[int, ...]:
        key = self.canon(name)
        if key not in self.array_dims:
            raise NameError("array not DIM'd: %s" % name)
        if len(indexes) != len(self.array_dims[key]):
            raise IndexError("wrong number of array indexes")
        coords = []
        for index in indexes:
            numeric_index = self.number(index)
            if not math.isfinite(numeric_index) or not numeric_index.is_integer():
                raise IndexError("array index must be an integer")
            coords.append(int(numeric_index))
        for index, size in zip(coords, self.array_dims[key]):
            if index < 0 or index >= size:
                raise IndexError("array index out of range")
        return tuple(coords)

    def get_array(self, name: str, indexes: list):
        coords = self.array_indexes(name, indexes)
        value = self.arrays[self.canon(name)].get(coords, "" if name.endswith("$") else 0.0)
        return int(self.number(value)) if name.endswith("%") else value

    def array_target(self, name: str):
        array = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*[%$]?)\s*\((.*)\)", name.strip())
        if not array:
            return None
        variable, indexes = array.groups()
        coords = self.array_indexes(variable, [self.eval(item) for item in split_csv(indexes)])
        return self.canon(variable), coords

    def eval(self, text: str):
        parser = ExpressionParser(self, lex(text))
        value = parser.parse()
        if parser.pos != len(parser.tokens):
            raise SyntaxError("trailing expression: %s" % text)
        return value

    def call(self, name: str, args: list):
        return_name = name
        name = name.upper().rstrip("%$")
        if name == "FNYESX":
            while True:
                self.call("FNGETIN", [])
                answer = str(self.get("WD1$")).strip().upper()
                if answer.startswith("Y"):
                    return -1
                if answer.startswith("N"):
                    return 0
                self.output("Please answer the question.\n")
        function_name = next(
            (key for key in self.function_programs if key.rstrip("%$") == name),
            None)
        if function_name is not None:
            variables, program = self.function_programs[function_name]
            self.trace("function_enter", name=function_name, arguments=self._json_value(args))
            old_program, old_lines = self.program, self.lines
            old_pc, old_index = self.pc, self.current_index
            old_return, old_for = self.return_stack, self.for_stack
            old_in_function = self.in_function
            old_stopped = self.stopped
            old_function_jump = self.function_jump
            old_jump_generation = self.jump_generation
            old_chain_generation = self.chain_generation
            old_chain_active = self.chain_active
            old_branch_state = (
                self.branch_resume_stack, self.active_if_return_target,
                self.branch_execution_active, self.branch_error_resume,
                self.resume_index, self.returning, self.skip_line,
            )
            old_values = [self.get(variable) for variable in variables]
            try:
                for variable, value in zip(variables, args):
                    self.set(variable, value)
            except Exception:
                for variable, value in zip(variables, old_values):
                    self.set(variable, value)
                raise
            self.program = program
            self.lines = sorted(program)
            self.pc = 0
            self.current_index = 0
            self.return_stack = []
            self.for_stack = []
            self.in_function = True
            self.function_jump = None
            self.branch_resume_stack = []
            self.active_if_return_target = None
            self.branch_execution_active = False
            self.branch_error_resume = False
            self.resume_index = None
            self.returning = False
            self.skip_line = False
            function_jump = None
            chain_happened = False
            try:
                self.run(reset=False, ignore_breakpoint=True)
                function_jump = self.function_jump
                chain_happened = ((self.chain_active and not old_chain_active)
                                  or self.chain_generation != old_chain_generation)
                return self.get(return_name)
            except ChainTransfer:
                chain_happened = True
                raise
            except Exception as error:
                if hasattr(error, "basic_branch_resume"):
                    del error.basic_branch_resume
                raise
            finally:
                chain_happened = (
                    chain_happened or
                    (self.chain_active and not old_chain_active) or
                    self.chain_generation != old_chain_generation
                )
                self.trace("function_exit", name=function_name,
                           chained=chain_happened)
                if not chain_happened or self.chain_target_error:
                    (self.branch_resume_stack, self.active_if_return_target,
                     self.branch_execution_active, self.branch_error_resume,
                     self.resume_index, self.returning,
                     self.skip_line) = old_branch_state
                if not chain_happened:
                    for variable, value in zip(variables, old_values):
                        self.set(variable, value)
                    self.program, self.lines = old_program, old_lines
                    self.pc, self.current_index = old_pc, old_index
                    self.return_stack, self.for_stack = old_return, old_for
                    self.in_function = old_in_function
                    self.stopped = old_stopped
                    self.function_jump = old_function_jump
                    self.jump_generation = old_jump_generation
                    self.chain_generation = old_chain_generation
                    self.chain_active = old_chain_active
                    if function_jump is not None and function_jump in old_program:
                        self.program, self.lines = old_program, old_lines
                        self.pc = old_lines.index(function_jump)
                        self.current_index = 0
                        self.jump_generation += 1
                        self.returning = True
                elif self.chain_target_error:
                    for variable, value in zip(variables, old_values):
                        self.set(variable, value)
                    self.program, self.lines = old_program, old_lines
                    self.pc, self.current_index = old_pc, old_index
                    self.return_stack, self.for_stack = old_return, old_for
                    self.in_function = old_in_function
                    self.stopped = old_stopped
                    self.function_jump = old_function_jump
                    self.jump_generation = old_jump_generation
                    self.chain_generation = old_chain_generation
                    self.chain_active = old_chain_active
                    self.chain_target_error = False
                else:
                    self.chain_active = old_in_function
                    self.in_function = old_in_function
                    self.stopped = False
        formula_name = next(
            (key for key in self.functions if key.rstrip("%$") == name), None)
        if formula_name is not None:
            variables, formula = self.functions[formula_name]
            old = [self.get(variable) for variable in variables]
            try:
                for variable, value in zip(variables, args):
                    self.set(variable, value)
            except Exception:
                for variable, value in zip(variables, old):
                    self.set(variable, value)
                raise
            try:
                value = self.eval(formula)
                if return_name.endswith("%"):
                    return int(self.number(value))
                if return_name.endswith("$"):
                    return str(value)
                return value
            finally:
                for variable, value in zip(variables, old):
                    self.set(variable, value)
        one = lambda f: f(self.number(args[0]))
        if name == "ABS": return one(abs)
        if name == "MOD": return self.number(args[0]) % self.number(args[1])
        if name == "ATN": return one(math.atan)
        if name == "COS": return one(math.cos)
        if name == "EXP": return one(math.exp)
        if name == "INT": return math.floor(self.number(args[0]))
        if name == "LOG": return one(math.log)
        if name == "SGN": return -1 if self.number(args[0]) < 0 else (1 if self.number(args[0]) > 0 else 0)
        if name == "SIN": return one(math.sin)
        if name == "SQR": return one(math.sqrt)
        if name == "TAN": return one(math.tan)
        if name == "ASC": return ord(str(args[0])[0])
        if name == "CHR": return chr(int(self.number(args[0])))
        if name == "LEN": return len(str(args[0]))
        if name == "LEFT": return str(args[0])[:int(self.number(args[1]))]
        if name == "RIGHT":
            position = int(self.number(args[1]))
            if return_name.upper() == "RIGHT$":
                return str(args[0])[-position:] if position > 0 else ""
            return str(args[0])[max(0, position - 1):]
        if name == "MID": return str(args[0])[int(self.number(args[1])) - 1:int(self.number(args[1])) - 1 + (int(self.number(args[2])) if len(args) > 2 else 32767)]
        if name == "INSTR":
            start = int(self.number(args[0])) - 1 if len(args) > 2 else 0
            haystack, needle = (str(args[1]), str(args[2])) if len(args) > 2 else (str(args[0]), str(args[1]))
            position = haystack.find(needle, start)
            return position + 1 if position >= 0 else 0
        if name == "ASCII": return ord(str(args[0])[0]) if str(args[0]) else 0
        if name == "STRING": return str(args[1]) * int(self.number(args[0]))
        if name == "SPACE": return " " * int(self.number(args[0]))
        if name == "CVT":
            value = str(args[0])
            options = int(self.number(args[1])) if len(args) > 1 else 0
            if options & 8:
                value = value.lstrip(" \t")
            if options & 16:
                value = re.sub(r"[ \t]+", " ", value)
            if options & 32:
                value = value.upper()
            if options & 128:
                value = value.rstrip(" \t")
            return value
        if name in ("STR", "NUM1"):
            value = self.number(args[0])
            return str(int(value)) if value.is_integer() else str(value)
        if name == "VAL":
            value = str(args[0]).strip()
            try:
                return self.number(value)
            except ValueError:
                match = re.search(r"([+-]?\d+(?:\.\d+)?)\s*$", value)
                if match:
                    return float(match.group(1))
                raise
        if name == "RND":
            value = self.number(args[0])
            if value < 0:
                self.rng.seed(value)
            elif value == 0:
                return self.last_random
            self.last_random = self.rng.random()
            return self.last_random
        if name == "TAB":
            column = (self.print_column if self.pending_print_column is None
                      else self.pending_print_column)
            return " " * max(0, int(self.number(args[0])) - column)
        if name == "SPC":
            return " " * max(0, int(self.number(args[0])))
        if name == "DATE":
            return (self.clock_date or datetime.date.today()).strftime("%d-%b-%y")
        if name == "TIME":
            if self.clock_seconds is not None:
                return self.clock_seconds
            now = datetime.datetime.now()
            return now.hour * 3600 + now.minute * 60 + now.second
        return self.get_array(return_name, args)

    def load(self, text: str, preserve_state: bool = False):
        """Load numbered source for a fresh execution, preserving configuration.

        DATA is collected while loading because READ follows DATA statements
        in source order, not execution order.  The DATA cursor itself is reset
        here; a later RESTORE changes only that cursor.
        """
        if not preserve_state:
            self._reset_execution_state()
        self.program.clear()
        self.data.clear()
        self.data_pos = 0
        logical_lines: list[str] = []
        current = ""
        for raw in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
            raw = raw.replace("\x00", " ")
            line = raw.strip()
            if not line:
                continue
            match = re.match(r"^(\d+)\s*(.*)", raw)
            if match:
                if current:
                    logical_lines.append(current)
                current = match.group(1) + " " + match.group(2).strip()
            elif current:
                current += " " + line
            elif line.startswith(("!", "REM")):
                continue
            else:
                raise SyntaxError("missing line number: %s" % raw)
        if current:
            logical_lines.append(current)
        for raw in logical_lines:
            match = re.match(r"(\d+)\s*(.*)", raw)
            if not match:
                raise SyntaxError("missing line number: %s" % raw)
            number, body = int(match.group(1)), match.group(2)
            if body.startswith("'"):
                body = "REM " + body[1:]
            statements = split_statements(body)
            combined = []
            position = 0
            def has_else(candidate: str) -> bool:
                match = re.match(r"IF\s*(.*?)\s*THEN\s*(.*)$",
                                 mask_quoted_text(candidate), re.I)
                return bool(match and split_if_else(candidate[match.start(2):])[1])

            while position < len(statements):
                statement = statements[position]
                if re.match(r"^IF\b", statement, re.I):
                    candidate = statement
                    end = position
                    while end + 1 < len(statements) and not has_else(candidate):
                        end += 1
                        candidate += ":" + statements[end]
                    if has_else(candidate):
                        statement = candidate + "".join(
                            ":" + part for part in statements[end + 1:])
                        position = len(statements) - 1
                combined.append(statement)
                position += 1
            self.program[number] = combined
        self.lines = sorted(self.program)
        self.compile_functions()
        for number in self.lines:
            for statement in self.program[number]:
                if statement.upper().startswith("DIM #"):
                    self.execute(statement, number, 0)
        for number in self.lines:
            for statement in self.program[number]:
                if statement.upper().startswith("DATA"):
                    self.data.extend(self.parse_data(statement[4:]))

    def compile_functions(self) -> None:
        self.function_programs.clear()
        self.functions.clear()
        active = None
        body: dict[int, list[str]] = {}
        variables: list[str] = []
        for number in self.lines:
            statements = self.program[number]
            for position, statement in enumerate(statements):
                match = re.match(
                    r"DEF\s+(FN[A-Z][A-Z0-9.]*)[%$]?"
                    r"(?:\(\s*([^)]*)\s*\))?\s*(?:=\s*(.*))?$",
                    statement.strip(), re.I)
                if match:
                    name, arguments, formula = match.groups()
                    key = name.upper()
                    variables = [item.strip() for item in split_csv(arguments or "")]
                    if formula:
                        self.functions[key] = (variables, formula)
                        active = None
                    else:
                        active = key
                        body = {}
                    remainder = statements[position + 1:]
                    if remainder and active:
                        end = next((offset for offset, item in enumerate(remainder)
                                    if item.strip().upper().startswith("FNEND")), None)
                        if end is None:
                            body[number] = remainder
                        else:
                            if end:
                                body[number] = remainder[:end]
                            self.function_programs[active] = (variables, body)
                            active = None
                            body = {}
                    break
                if active:
                    if statement.strip().upper().startswith("FNEND"):
                        body.setdefault(number, []).append("FNEND")
                        self.function_programs[active] = (variables, body)
                        active = None
                        body = {}
                    else:
                        body.setdefault(number, []).append(statement)
        if active:
            self.function_programs[active] = (variables, body)

    def skip_function_definition(self, line: int, index: int) -> None:
        start_line_position = (
            self.lines.index(line) if line in self.program else self.pc)
        for line_position in range(start_line_position, len(self.lines)):
            current_line = self.lines[line_position]
            start = index + 1 if current_line == line else 0
            for statement_position in range(
                    start, len(self.program[current_line])):
                if self.program[current_line][statement_position].strip().upper() == "FNEND":
                    self.pc = line_position
                    self.resume_index = statement_position + 1
                    self.jump_generation += 1
                    return
        self.pc = len(self.lines)
        self.current_index = 0
        self.jump_generation += 1

    def parse_data(self, text: str) -> list[object]:
        values = []
        for item in split_csv(text):
            item = item.strip()
            if item.startswith('"') and item.endswith('"'):
                values.append(item[1:-1])
            elif re.fullmatch(r"[A-Za-z][A-Za-z0-9]*\$?", item):
                # Classic BASIC DATA commonly leaves string literals
                # unquoted, as in DATA BLACK,WHITE,RED.
                values.append(item)
            else:
                values.append(self.eval(item))
        return values

    def jump(self, line: int):
        if line not in self.program:
            raise RuntimeError("undefined line %d" % line)
        self.trace("jump", target=line)
        self.pc = self.lines.index(line)
        self.jump_generation += 1

    def run(self, reset: bool = True, max_steps: int | None = None,
            ignore_breakpoint: bool = False):
        """Run until STOP/END, a breakpoint, or a debugger step boundary.

        ``pc`` identifies a BASIC line, while ``current_index`` identifies a
        colon-separated statement within that line.  A jump to another line
        must reset the statement index; FOR/NEXT and RETURN instead use
        ``resume_index`` to resume at a deliberate position.
        """
        if reset:
            self.pc = 0
            self.stopped = False
            self.skip_line = False
            self.resume_index = None
            self.returning = False
            self.current_index = 0
            self.branch_resume_stack = []
            self.branch_error_resume = False
            self.return_stack = []
            self.for_stack = []
        self.paused = False
        self.pause_reason = ""
        steps = 0
        while (not self.stopped and
               (self.pc < len(self.lines) or
                (self.branch_resume_stack and
                 not self.branch_resume_stack[-1].get("suspended")))):
            if self.branch_resume_stack:
                resume = self.branch_resume_stack[-1]
                if resume.get("suspended"):
                    pass
                else:
                    statements = resume["statements"]
                    position = resume["position"]
                    if position >= len(statements):
                        self.branch_resume_stack.pop()
                        return_target = resume.get("return_target")
                        if isinstance(return_target, tuple):
                            target_pc, target_index = return_target
                            if target_pc < len(self.lines):
                                self.pc = target_pc
                                self.current_index = target_index
                                self.resume_index = None
                                self.jump_generation += 1
                            else:
                                self.pc = len(self.lines)
                                self.current_index = 0
                        continue
                    if max_steps is not None and steps >= max_steps:
                        self.paused = True
                        self.pause_reason = "single-step"
                        return
                    statement = statements[position]
                    resume["position"] = position + 1
                    line = resume["line"]
                    index = resume["index"]
                    old_pc = self.pc
                    old_jump_generation = self.jump_generation
                    old_return_depth = len(self.return_stack)
                    old_branch_stack = self.branch_resume_stack
                    self.active_if_return_target = resume.get("return_target")
                    self.branch_execution_active = True
                    steps += 1
                    self.trace("execute", source_line=line, statement_text=statement)
                    try:
                        if re.fullmatch(r"\d+", statement.strip()):
                            self.jump(int(statement.strip()))
                        else:
                            self.execute(statement, line, index)
                    except ChainTransfer:
                        if self.in_function:
                            raise
                        self.stopped = False
                        self.in_function = False
                        self.return_stack = []
                        self.for_stack = []
                        self.branch_resume_stack = []
                        self.returning = False
                        continue
                    except Exception as error:
                        self.last_error_detail = "line %d: %s: %s" % (
                            line, statement, error)
                        self.trace("error", error=repr(error),
                                   detail=self.last_error_detail)
                        error_line = getattr(error, "basic_line", line)
                        error_statement = getattr(error, "basic_statement", statement)
                        if (not self.in_function and self.error_handler is not None
                                and self.error_handler in self.program):
                            self.err = 5 if isinstance(error, FileNotFoundError) else 10
                            self.erl = error_line
                            self.error_resume = (old_pc, 0)
                            nested = getattr(error, "basic_branch_resume", [])
                            if isinstance(nested, dict):
                                nested = [nested]
                            if self.branch_error_resume:
                                old_base, old_failed = self.branch_error_resume
                                start = next((i for i, frame in enumerate(
                                    self.branch_resume_stack) if frame is old_base), None)
                                end = next((i for i, frame in enumerate(
                                    self.branch_resume_stack) if frame is old_failed), None)
                                if start is not None and end is not None and start <= end:
                                    del self.branch_resume_stack[start:end + 1]
                            base_position = len(self.branch_resume_stack) - 1
                            while (base_position > 0 and not
                                   self.branch_resume_stack[base_position - 1].get("suspended")):
                                base_position -= 1
                            base = self.branch_resume_stack[base_position]
                            resume["suspended"] = False
                            self.branch_resume_stack.extend(nested)
                            failed = nested[-1] if nested else resume
                            failed["suspended"] = True
                            self.branch_error_resume = (base, failed)
                            self.jump(self.error_handler)
                            self.current_index = 0
                            self.skip_line = False
                            continue
                        if self.in_function:
                            error.basic_line = error_line
                            error.basic_statement = error_statement
                            raise
                        raise RuntimeError(
                            "line %d: %s: %s" % (
                                error_line, error_statement, error)
                        ) from error
                    finally:
                        self.active_if_return_target = None
                        self.branch_execution_active = False
                    if self.skip_line:
                        self.skip_line = False
                        if (self.branch_resume_stack and
                                self.branch_resume_stack[-1] is resume):
                            resume["position"] = len(statements)
                    if self.returning:
                        self.returning = False
                        if self.jump_generation != old_jump_generation:
                            while (self.branch_resume_stack
                                   and not self.branch_resume_stack[-1].get("suspended")):
                                self.branch_resume_stack.pop()
                            self.current_index = 0
                            self.resume_index = None
                        continue
                    if self.pc != old_pc or self.jump_generation != old_jump_generation:
                        if self.branch_resume_stack is not old_branch_stack:
                            self.current_index = 0
                            continue
                        if len(self.return_stack) > old_return_depth:
                            resume["suspended"] = True
                            resume["return_depth"] = len(self.return_stack)
                        else:
                            while (self.branch_resume_stack
                                   and not self.branch_resume_stack[-1].get("suspended")):
                                self.branch_resume_stack.pop()
                        self.current_index = 0
                        continue
                    continue
            line = self.lines[self.pc]
            if (not ignore_breakpoint and self.current_index == 0
                    and line in self.breakpoints):
                self.paused = True
                self.pause_reason = "breakpoint at %d" % line
                return
            ignore_breakpoint = False
            statements = self.program[line]
            index = self.resume_index if self.resume_index is not None else self.current_index
            self.resume_index = None
            jumped = False
            while index < len(statements) and not self.stopped:
                self.current_index = index
                if max_steps is not None and steps >= max_steps:
                    self.paused = True
                    self.pause_reason = "single-step"
                    return
                old_pc = self.pc
                old_jump_generation = self.jump_generation
                steps += 1
                self.trace("execute", source_line=line, statement_text=statements[index])
                try:
                    self.execute(statements[index], line, index)
                except ChainTransfer:
                    if self.in_function:
                        raise
                    self.stopped = False
                    self.in_function = False
                    self.return_stack = []
                    self.for_stack = []
                    self.branch_resume_stack = []
                    self.returning = False
                    jumped = True
                    break
                except Exception as error:
                    self.last_error_detail = "line %d: %s: %s" % (
                        line, statements[index], error)
                    self.trace("error", error=repr(error), detail=self.last_error_detail)
                    error_line = getattr(error, "basic_line", line)
                    error_statement = getattr(
                        error, "basic_statement", statements[index])
                    self.last_error_detail = "line %d: %s: %s" % (
                        error_line, error_statement, error)
                    if (not self.in_function and self.error_handler is not None
                            and self.error_handler in self.program):
                        self.err = 5 if isinstance(error, FileNotFoundError) else 10
                        self.erl = error_line
                        self.error_resume = (old_pc, index)
                        if self.branch_error_resume:
                            base, _ = self.branch_error_resume
                            for position, frame in enumerate(self.branch_resume_stack):
                                if frame is base:
                                    del self.branch_resume_stack[position:]
                                    break
                            self.branch_error_resume = False
                        branch = getattr(error, "basic_branch_resume", None)
                        if branch is not None:
                            frames = branch if isinstance(branch, list) else [branch]
                            self.branch_resume_stack.extend(frames)
                            frames[-1]["suspended"] = True
                            self.branch_error_resume = (frames[0], frames[-1])
                        self.trace("error_handler", target=self.error_handler,
                                   err=self.err, erl=self.erl)
                        self.jump(self.error_handler)
                        self.current_index = 0
                        jumped = True
                        break
                    if self.in_function:
                        error.basic_line = error_line
                        error.basic_statement = error_statement
                        raise
                    raise RuntimeError(
                        "line %d: %s: %s" % (error_line, error_statement, error)
                    ) from error
                if self.returning:
                    self.returning = False
                    jumped = True
                    break
                if self.resume_index is not None:
                    if self.pc != old_pc or self.jump_generation != old_jump_generation:
                        jumped = True
                        break
                    index = self.resume_index
                    self.resume_index = None
                    continue
                if self.pc != old_pc or self.jump_generation != old_jump_generation:
                    self.current_index = 0
                    jumped = True
                    break
                if self.skip_line:
                    self.skip_line = False
                    break
                index += 1
            if not jumped:
                self.pc += 1
                self.current_index = 0
        self.paused = False

    def continue_run(self):
        self.run(reset=False, ignore_breakpoint=True)

    def step(self):
        self.run(reset=False, max_steps=1, ignore_breakpoint=True)

    def pending_branch_statement(self):
        if self.branch_resume_stack:
            branch = self.branch_resume_stack[-1]
            if not branch.get("suspended"):
                position = branch["position"] - int(self.branch_execution_active)
                if 0 <= position < len(branch["statements"]):
                    return branch["line"], branch["index"], branch["statements"][position]
        return None

    def location(self) -> tuple[int | None, int]:
        branch = self.pending_branch_statement()
        if branch is not None:
            return branch[0], branch[1]
        if self.pc >= len(self.lines):
            return None, self.current_index
        return self.lines[self.pc], self.current_index

    def debug_where(self) -> str:
        line, index = self.location()
        if line is None:
            return "program stopped"
        branch = self.pending_branch_statement()
        statement = (branch[2] if branch is not None else
                     self.program[line][index] if index < len(self.program[line]) else "")
        return ("line %d statement %d: %s\nGOSUB stack: %s\nFOR stack: %s"
                % (line, index, statement, self.return_stack, self.for_stack))

    def debug_vars(self) -> str:
        return "\n".join("%s = %r" % item for item in sorted(self.vars.items())) or "(no scalar variables)"

    def debug_arrays(self) -> str:
        if not self.arrays:
            return "(no arrays)"
        return "\n".join("%s%s = %s" % (name, self.array_dims.get(name, ()), self.arrays[name])
                         for name in sorted(self.arrays))

    def debug_data(self) -> str:
        values = ", ".join(repr(value) for value in self.data)
        return "READ pointer: %d\nDATA: %s" % (self.data_pos, values)

    def debug_set(self, target: str, expression: str) -> str:
        target = target.strip()
        expression = expression.strip()
        if not target or not expression:
            raise SyntaxError("SET requires a target and expression")
        value = self.eval(expression)

        data_match = re.fullmatch(r"DATA\s*\(\s*(\d+)\s*\)", target, re.I)
        if data_match:
            position = int(data_match.group(1))
            if not 1 <= position <= len(self.data):
                raise IndexError("DATA index out of range: %d" % position)
            self.data[position - 1] = value
            return "DATA(%d) = %r" % (position, value)

        array_match = re.fullmatch(
            r"([A-Za-z][A-Za-z0-9]*[%$]?)\s*\((.*)\)", target)
        if array_match:
            name, index_text = array_match.groups()
            key = self.canon(name)
            coords = self.array_indexes(name, [self.eval(part) for part in split_csv(index_text)])
            self.set_array_value(key, coords, value)
            return "%s%s = %r" % (name, coords, self.arrays[key][coords])

        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*[%$]?", target):
            raise SyntaxError("invalid SET target: %s" % target)
        self.set(target, value)
        return "%s = %r" % (target, self.get(target))

    def debug_ast(self) -> str:
        line, index = self.location()
        if line is None:
            return "(program stopped)"
        branch = self.pending_branch_statement()
        statement = branch[2] if branch is not None else self.program[line][index]
        return "line %d statement %d\n%s" % (line, index, statement_ast(statement).render())

    def debug_list(self, line: int | None = None) -> str:
        if not self.lines:
            return "(no program loaded)"
        if line is None:
            line = self.location()[0] or self.lines[0]
        position = self.lines.index(line) if line in self.lines else 0
        selected = self.lines[max(0, position - 2):position + 3]
        return "\n".join("%s%d %s" % ("> " if value == line else "  ",
                                      value, ":".join(self.program[value]))
                        for value in selected)

    def resolve_path(self, name: str) -> Path:
        name = name.strip().strip('"')
        name = re.sub(r"^[A-Za-z]+:", "", name)
        name = re.sub(r"<\d+>$", "", name)
        original = Path(name)
        path = original if original.is_absolute() else self.base_dir / original
        if not path.exists() and not original.is_absolute() and path.parent.is_dir():
            folded = path.name.casefold()
            matches = [item for item in path.parent.iterdir()
                       if item.name.casefold() == folded]
            if matches:
                return matches[0]
        return path

    def open_file(self, channel: int, name: str, mode: str) -> None:
        self.close_file(channel)
        name = name.strip().strip('"')
        # BASIC-PLUS uses a trailing <n> on sequential files to request a
        # record allocation size; it is not part of the host filename.
        name = re.sub(r"<\s*\d+\s*>$", "", name)
        if name.upper().startswith("KB:"):
            self.files[channel] = self.stdin if "r" in mode else self.stdout
            self.file_names[channel] = name
            self.file_modes[channel] = mode
            return
        path = self.resolve_path(name)
        snapshot = Path(str(path) + ".json")
        if "w" in mode and snapshot.exists():
            snapshot.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        sidecar_only_input = "r" in mode and not path.exists() and snapshot.exists()
        self.files[channel] = (
            io.StringIO() if sidecar_only_input
            else open(path, mode, encoding="utf-8", newline="")
        )
        self.file_names[channel] = str(path)
        self.file_modes[channel] = mode
        self.trace("open", channel=channel, name=str(path), mode=mode)
        if "r" in mode and snapshot.exists():
            with open(snapshot, encoding="utf-8") as handle:
                self.file_snapshots[channel] = self.decode_file_snapshot(
                    json.load(handle))
            self.restore_file_arrays(channel)
        if "r" in mode:
            try:
                self.record_buffers[channel] = bytearray(path.read_bytes())
            except OSError:
                self.record_buffers[channel] = bytearray()
            if not self.record_buffers[channel] and channel in self.file_snapshots:
                self.record_buffers[channel] = bytearray(
                    json.dumps(self.encode_file_snapshot(
                        self.file_snapshots[channel])).encode("utf-8")
                )
        else:
            self.record_buffers[channel] = bytearray()

    def close_file(self, channel: int) -> None:
        stream = self.files.pop(channel, None)
        name = self.file_names.pop(channel, None)
        mode = self.file_modes.pop(channel, "")
        if name:
            self.trace("close", channel=channel, name=name, mode=mode)
        if stream is not None and stream not in (
                sys.stdin, sys.stdout, sys.stderr, self.stdin, self.stdout):
            stream.close()
        if (name and "w" in mode and channel in self.record_output_channels):
            with open(name, "wb") as handle:
                handle.write(self.record_buffers.get(channel, b""))
        snapshot_override = self.file_snapshot_overrides.pop(channel, None)
        if name and channel in self.file_schemas and (
                "w" in mode or channel in self.file_snapshots):
            snapshot = snapshot_override
            if snapshot is None:
                snapshot = {
                    key: self.arrays.get(self.canon(key), {})
                    for key in self.file_schemas[channel]
                }
                snapshot["__dims__"] = {
                    key: self.array_dims.get(self.canon(key), ())
                    for key in self.file_schemas[channel]
                }
            with open(name + ".json", "w", encoding="utf-8") as handle:
                json.dump(self.encode_file_snapshot(snapshot), handle,
                          allow_nan=False)
        if (name and "w" in mode and channel in self.file_schemas
                and Path(name).exists() and Path(name).stat().st_size == 0):
            Path(name).unlink()
        self.record_buffers.pop(channel, None)
        self.record_output_channels.discard(channel)
        self.record_widths.pop(channel, None)
        self.file_print_columns.pop(channel, None)
        self.file_snapshots.pop(channel, None)
        self.record_fields.pop(channel, None)
        self.record_field_sources = {
            variable: source for variable, source in self.record_field_sources.items()
            if source != channel
        }

    def close_all_files(self) -> None:
        for channel in list(self.files):
            self.close_file(channel)

    def restore_file_arrays(self, channel: int) -> None:
        snapshot = self.file_snapshots.get(channel, {})
        for name in self.file_schemas.get(channel, []):
            key = self.canon(name)
            if name in snapshot:
                self.arrays[key] = snapshot[name]
            if name in snapshot.get("__dims__", {}):
                self.array_dims[key] = tuple(snapshot["__dims__"][name])

    @staticmethod
    def encode_file_snapshot(snapshot: dict[str, object]) -> dict:
        arrays = {}
        for name, values in snapshot.items():
            if name == "__dims__":
                continue
            if not isinstance(values, dict):
                raise ValueError("invalid mapped array snapshot")
            arrays[name] = [
                {"indexes": list(indexes), "value": value}
                for indexes, value in values.items()
            ]
        dimensions = snapshot.get("__dims__", {})
        if not isinstance(dimensions, dict):
            raise ValueError("invalid mapped array dimensions")
        return {
            "arrays": arrays,
            "dimensions": {
                name: list(dims) for name, dims in dimensions.items()
            },
        }

    @staticmethod
    def decode_file_snapshot(payload: object) -> dict[str, object]:
        if not isinstance(payload, dict) or set(payload) != {
                "arrays", "dimensions"}:
            raise ValueError("invalid mapped array snapshot")
        arrays, dimensions = payload["arrays"], payload["dimensions"]
        if (not isinstance(arrays, dict) or not isinstance(dimensions, dict)
                or set(arrays) != set(dimensions)):
            raise ValueError("invalid mapped array snapshot")
        decoded_dimensions = {}
        for name, dims in dimensions.items():
            if (not isinstance(name, str) or name not in arrays
                    or not isinstance(dims, list) or not dims
                    or any(type(size) is not int or size < 0 for size in dims)):
                raise ValueError("invalid mapped array dimensions")
            decoded_dimensions[name] = tuple(dims)
        snapshot: dict[str, object] = {}
        for name, entries in arrays.items():
            if not isinstance(name, str) or not re.fullmatch(
                    r"[A-Za-z][A-Za-z0-9]*[%$]?", name):
                raise ValueError("invalid mapped array name")
            if not isinstance(entries, list):
                raise ValueError("invalid mapped array values")
            values = {}
            for entry in entries:
                if not isinstance(entry, dict) or set(entry) != {
                        "indexes", "value"}:
                    raise ValueError("invalid mapped array value")
                indexes, value = entry["indexes"], entry["value"]
                if (not isinstance(indexes, list)
                        or any(type(index) is not int or index < 0
                               for index in indexes)
                        or len(indexes) != len(decoded_dimensions[name])
                        or any(index >= size for index, size in zip(
                            indexes, decoded_dimensions[name]))
                        or not isinstance(value, (str, int, float, bool))
                        or (isinstance(value, float) and not math.isfinite(value))):
                    raise ValueError("invalid mapped array value")
                values[tuple(indexes)] = value
            snapshot[name] = values
        snapshot["__dims__"] = decoded_dimensions
        return snapshot

    def file_stream(self, channel: int) -> TextIO:
        if channel not in self.files:
            raise IOError("file not open: %d" % channel)
        return self.files[channel]

    def input_file_values(self, channel: int, line_input: bool = False) -> list[str]:
        line = self.file_stream(channel).readline()
        if line == "":
            raise EOFError("end of file")
        if line_input:
            self.trace("input", channel=channel, line_input=True, value=line)
            return [line]
        line = line.rstrip("\r\n")
        self.trace("input", channel=channel, line_input=False, value=line)
        return split_input_fields(line)

    def execute_modifier(self, text: str, line: int, index: int) -> bool:
        masked = mask_quoted_text(text)
        if masked.upper().startswith(("IF ", "IF\t", "UNLESS ")):
            return False
        match = re.match(r"^(.*?)\s+(UNLESS|IF)\s+(.+)$", masked, re.I)
        if match and not re.search(r"\s+FOR\s+", match.group(3), re.I):
            statement = text[:match.start(1) + len(match.group(1))]
            condition = text[match.start(3):match.end(3)]
            modifier = match.group(2)
            truth = self.number(self.eval(condition)) != 0
            if modifier.upper() == "UNLESS":
                truth = not truth
            if truth:
                self.execute(statement.strip(), line, index)
            return True
        nested = re.match(
            r"^(.*?)\s+FOR\s+([A-Za-z][A-Za-z0-9]*[%$]?)\s*=\s*(.*?)"
            r"\s+TO\s+(.*?)\s+FOR\s+(.+)$", masked, re.I)
        if nested:
            statement = text[:nested.end(1)]
            name = nested.group(2)
            start = text[nested.start(3):nested.end(3)]
            stop = text[nested.start(4):nested.end(4)]
            inner = text[nested.start(5):nested.end(5)]
            current = self.number(self.eval(start))
            finish = self.number(self.eval(stop))
            while current <= finish:
                self.set(name, current)
                state = (self.pc, self.jump_generation, self.chain_generation,
                         self.stopped, self.returning)
                self.execute(statement.strip() + " FOR " + inner, line, index)
                if state != (self.pc, self.jump_generation, self.chain_generation,
                             self.stopped, self.returning):
                    return True
                current += 1
            return True
        match = re.match(
            r"^(.*?)\s+FOR\s+([A-Za-z][A-Za-z0-9]*[%$]?)\s*=\s*(.*?)"
            r"\s+TO\s+(.*?)(?:\s+STEP\s+(.*))?$", masked, re.I)
        if match:
            statement = text[:match.end(1)]
            name = match.group(2)
            start = text[match.start(3):match.end(3)]
            stop = text[match.start(4):match.end(4)]
            step = (text[match.start(5):match.end(5)]
                    if match.group(5) is not None else None)
            current = self.number(self.eval(start))
            finish = self.number(self.eval(stop))
            increment = self.number(self.eval(step)) if step else 1
            while (current <= finish if increment >= 0 else current >= finish):
                self.set(name, current)
                state = (self.pc, self.jump_generation, self.chain_generation,
                         self.stopped, self.returning)
                self.execute(statement.strip(), line, index)
                if state != (self.pc, self.jump_generation, self.chain_generation,
                             self.stopped, self.returning):
                    return True
                current += increment
            return True
        match = re.match(r"^(.*?)\s+UNTIL\s+(.+)$", masked, re.I)
        if match:
            statement = text[:match.end(1)]
            condition = text[match.start(2):match.end(2)]
            for _ in range(100000):
                state = (self.pc, self.jump_generation, self.chain_generation,
                         self.stopped, self.returning)
                self.execute(statement.strip(), line, index)
                if state != (self.pc, self.jump_generation, self.chain_generation,
                             self.stopped, self.returning):
                    return True
                if self.number(self.eval(condition)) != 0:
                    break
            else:
                raise RuntimeError("UNTIL loop exceeded iteration limit")
            return True
        return False

    def execute(self, statement: str, line: int, index: int):
        """Execute one statement and update the explicit machine state.

        Statements may change the next program location, push or pop a control
        stack, or request that the rest of the current line be skipped.  The
        outer run loop observes those state changes after this method returns.
        """
        text = statement.strip()
        upper = text.upper()
        if not text or upper.startswith(("REM", "!")) or text.startswith("'"):
            return
        if self.execute_modifier(text, line, index):
            return
        if upper in ("EXTEND", "RANDOMIZE"):
            if upper == "RANDOMIZE" and self.fixed_seed is None:
                self.rng.seed()
            return
        match = re.match(r"ON\s+ERROR\s+GOTO\s+(\d+)", text, re.I)
        if match:
            self.error_handler = int(match.group(1))
            return
        if upper.startswith("RESUME"):
            target = text[6:].strip()
            if target and target.upper() != "NEXT":
                self.jump(int(self.number(self.eval(target))))
                if self.branch_error_resume:
                    base, _ = self.branch_error_resume
                    for position, frame in enumerate(self.branch_resume_stack):
                        if frame is base:
                            del self.branch_resume_stack[position:]
                            break
                    self.branch_error_resume = False
            elif self.branch_error_resume:
                _, resume = self.branch_error_resume
                for position, frame in enumerate(self.branch_resume_stack):
                    if frame is resume:
                        del self.branch_resume_stack[position + 1:]
                        break
                if any(frame is resume for frame in self.branch_resume_stack):
                    if not target:
                        resume["position"] = max(0, resume["position"] - 1)
                    resume["suspended"] = False
                self.branch_error_resume = False
                self.resume_index = None
                self.skip_line = False
                self.returning = True
            elif self.error_resume is not None:
                self.pc, self.resume_index = self.error_resume
                if target:
                    self.resume_index += 1
                self.returning = True
            return
        if upper.startswith("OPEN"):
            match = re.match(
                r'OPEN\s+(.+?)(?:\s+FOR\s+(INPUT|OUTPUT))?'
                r'\s+AS\s+FILE\s+(\d+)%?', text, re.I)
            if not match:
                raise SyntaxError(text)
            name, direction, channel = match.groups()
            name = str(self.eval(name))
            self.open_file(int(channel), name, "r" if (direction or "INPUT").upper() == "INPUT" else "w")
            return
        if re.match(r"^CLOSE(?:\s|$)", text, re.I):
            for item in split_csv(text[5:].strip()):
                self.close_file(int(self.number(self.eval(item))))
            return
        if upper.startswith("KILL"):
            path = self.resolve_path(str(self.eval(text[4:].strip())))
            for channel, name in list(self.file_names.items()):
                if Path(name).resolve() == path.resolve():
                    self.close_file(channel)
            if path.exists():
                path.unlink()
            for suffix in (".json", ".pkl"):
                snapshot = Path(str(path) + suffix)
                if snapshot.exists():
                    snapshot.unlink()
            return
        if re.match(r"^CHAIN(?:\s|$)", upper):
            target, target_line = split_chain_arguments(text[5:])
            target = str(self.eval(target))
            line_number = (int(self.number(self.eval(target_line)))
                           if target_line else None)
            target_path = Path(target)
            if target_path.suffix.lower() != ".bas":
                target = str(target_path.with_suffix(".bas"))
            path = self.resolve_path(target)
            self.trace("chain", target=str(path), target_line=target_line,
                       source=self.source_name)
            old_source_name = self.source_name
            self.source_name = str(path)
            self.chain_active = True
            self.chain_target_error = False
            previous = (
                self.program, self.lines, self.data, self.data_pos,
                self.functions, self.function_programs, self.arrays.copy(),
                self.array_dims.copy(), self.file_schemas.copy(), self.vars.copy(),
                self.record_field_sources.copy(),
            )
            self.program, self.data = {}, []
            self.functions, self.function_programs = {}, {}
            try:
                with open(path, encoding="utf-8", errors="replace") as handle:
                    source = handle.read()
                self.load(source, preserve_state=True)
                if line_number is not None and line_number not in self.program:
                    raise RuntimeError("undefined line %d" % line_number)
            except Exception:
                (self.program, self.lines, self.data, self.data_pos,
                 self.functions, self.function_programs, self.arrays,
                 self.array_dims, self.file_schemas, self.vars,
                 self.record_field_sources) = previous
                self.source_name = old_source_name
                self.chain_target_error = self.in_function
                if not self.in_function:
                    self.chain_active = False
                raise
            self.stopped = False
            self.return_stack = []
            self.for_stack = []
            self.resume_index = None
            self.returning = False
            self.branch_resume_stack = []
            self.active_if_return_target = None
            self.branch_execution_active = False
            self.branch_error_resume = False
            if line_number is not None:
                self.jump(line_number)
            elif self.lines:
                self.jump(self.lines[0])
            else:
                self.pc = 0
                self.jump_generation += 1
            self.current_index = 0
            self.chain_generation += 1
            if self.in_function:
                raise ChainTransfer()
            self.chain_active = False
            return
        match = re.match(r"INPUT\s+(?:LINE\s+)?#\s*(\d+)%?\s*,\s*(.*)$", text, re.I)
        if match:
            channel, targets = int(match.group(1)), split_csv(match.group(2))
            line_input = upper.startswith("INPUT LINE")
            target_text = match.group(2).strip()
            if target_text.startswith(('"', "'")):
                end = target_text.find(target_text[0], 1)
                if end < 0:
                    raise SyntaxError("unterminated INPUT prompt")
                target_text = target_text[end + 1:].lstrip(" ;,")
                targets = split_csv(target_text)
            values = self.input_file_values(channel, line_input)
            if len(values) < len(targets):
                for target in targets[len(values):]:
                    values.append("" if target.strip().split("(", 1)[0].rstrip().endswith("$")
                                  else "0")
            for target, value in zip(targets, values):
                self.assign_input_value(
                    target, self.parse_input_value(target, value, line_input))
            return
        match = re.match(r"PRINT\s+#\s*(\d+)%?\s*,?\s*(.*)$", text, re.I)
        if match:
            channel, content = int(match.group(1)), match.group(2)
            stream = self.file_stream(channel)
            old_output = self.output
            old_print_column = self.print_column
            old_pending_print_column = self.pending_print_column
            self.output = lambda value: write_stream(stream, value)
            self.print_column = self.file_print_columns.get(channel, 0)
            self.pending_print_column = None
            try:
                self.print_statement(content)
            finally:
                self.file_print_columns[channel] = self.print_column
                self.output = old_output
                self.print_column = old_print_column
                self.pending_print_column = old_pending_print_column
            return
        match = re.match(r"END\s+#\s*(\d+)%?", text, re.I)
        if match:
            self.close_file(int(match.group(1)))
            return
        if upper.startswith("MAT"):
            match = re.match(r"MAT\s+(READ|INPUT)\s*(?:#\s*(\d+)%?\s*,?\s*)?(.+)$", text, re.I)
            if not match:
                raise SyntaxError(text)
            operation, channel, target = match.groups()
            target = target.strip()
            if operation.upper() == "READ":
                dimensions = self.array_dims.get(self.canon(target))
                if dimensions is None:
                    raise NameError("array not DIM'd: %s" % target)
                count = math.prod(max(0, size - 1) for size in dimensions)
                if self.data_pos + count > len(self.data):
                    raise IndexError("out of DATA")
                indexes = list(islice(
                    product(*(range(1, size) for size in dimensions)), count))
                values = self.data[self.data_pos:self.data_pos + count]
                self.data_pos += count
            else:
                values = self.input_file_values(int(channel)) if channel else []
                self.set("NUM", len(values))
            array_name = target
            if self.canon(array_name) not in self.array_dims:
                raise NameError("array not DIM'd: %s" % target)
            if operation.upper() == "READ":
                targets = indexes[:len(values)]
            else:
                targets = [(index + 1,) for index in range(len(values))]
            if operation.upper() == "READ":
                for coords, value in zip(targets, values):
                    key = self.canon(array_name)
                    self.set_array_value(
                        key, coords,
                        self.parse_input_value(array_name, str(value)))
            else:
                for index, value in enumerate(values):
                    try:
                        self.assign_input_value(
                            "%s(%d)" % (array_name, index + 1),
                            self.parse_input_value(array_name, str(value)),
                        )
                    except IndexError:
                        break
            return
        match = re.match(r"FIELD\s+#\s*(\d+)%?\s*,\s*(\d+)%?\s+AS\s+([A-Za-z][A-Za-z0-9]*\$?)", text, re.I)
        if match:
            channel, width, variable = match.groups()
            channel_number = int(channel)
            self.record_fields.setdefault(channel_number, []).append((int(width), variable))
            self.record_widths[channel_number] = sum(
                item[0] for item in self.record_fields[channel_number]
            )
            self.set(variable, " " * int(width))
            return
        match = re.match(r"(GET|PUT)\s+#\s*(\d+)%?\s*,\s*RECORD\s+(.+)$", text, re.I)
        if match:
            operation, channel_text, record_text = match.groups()
            channel, record = int(channel_text), int(self.number(self.eval(record_text)))
            fields = self.record_fields.get(channel, [])
            width = self.record_widths.get(channel, sum(item[0] for item in fields))
            if width <= 0:
                raise IOError("record channel has no FIELD layout: %d" % channel)
            buffer = self.record_buffers.setdefault(channel, bytearray())
            start = max(0, record - 1) * width
            end = start + width
            if operation.upper() == "GET":
                record_data = bytes(buffer[start:end]).ljust(width, b" ")
                offset = 0
                for field_width, variable in fields:
                    value = record_data[offset:offset + field_width]
                    self.set(variable, value.decode("latin-1"))
                    if channel in self.file_snapshots:
                        self.record_field_sources[self.canon(variable)] = channel
                    offset += field_width
            else:
                sources = {self.record_field_sources.get(self.canon(variable))
                           for _, variable in fields}
                source_snapshot = (self.file_snapshots.get(next(iter(sources)))
                                   if len(sources) == 1 and None not in sources
                                   else None)
                if source_snapshot is not None:
                    dimensions = source_snapshot.get("__dims__", {})
                    destination = self.file_schemas.get(channel, [])
                    if (set(dimensions) != set(destination) or
                            any(tuple(dimensions[name]) != self.array_dims.get(
                                self.canon(name)) for name in destination)):
                        source_snapshot = None
                if source_snapshot is not None:
                    self.file_snapshot_overrides[channel] = source_snapshot
                else:
                    self.file_snapshot_overrides.pop(channel, None)
                record_data = bytearray()
                for field_width, variable in fields:
                    value = str(self.get(variable))
                    try:
                        encoded = value.encode("latin-1")
                    except UnicodeEncodeError:
                        encoded = value.encode("utf-8")
                    record_data.extend(encoded[:field_width].ljust(field_width, b" "))
                if len(buffer) < end:
                    buffer.extend(b" " * (end - len(buffer)))
                buffer[start:end] = record_data
                self.record_output_channels.add(channel)
            return
        if upper.startswith("IF"):
            match = re.match(r"IF\s*(.*?)\s*THEN\s*(.*)$", mask_quoted_text(text), re.I)
            if not match:
                raise SyntaxError(text)
            condition = text[match.start(1):match.end(1)]
            action = text[match.start(2):]
            branches = split_if_else(action)
            truth = self.number(self.eval(condition)) != 0
            selected = branches[0] if truth else branches[1]
            if selected:
                branch_statements = split_branch_statements(selected)
                remaining = ([] if self.branch_execution_active else
                             self.program[line][index + 1:])
                has_gosub = any(re.match(
                    r"^(GOSUB|ON\s+.+?\s+GOSUB)\b",
                    item.strip(), re.I) for item in branch_statements + remaining)
                if has_gosub:
                    branch_statements.extend(remaining)
                    nested = self.branch_execution_active
                    if nested:
                        return_target = None
                    else:
                        position = self.lines.index(line) + 1
                        return_target = ((position, 0) if position < len(self.lines)
                                         else (len(self.lines), 0))
                    self.branch_resume_stack.append({
                        "statements": branch_statements,
                        "position": 0,
                        "line": line,
                        "index": index,
                        "return_target": return_target,
                        "suspended": False,
                    })
                    self.skip_line = True
                else:
                    for branch_position, branch_statement in enumerate(branch_statements):
                        state = (self.pc, self.jump_generation, self.chain_generation,
                                 self.stopped, self.returning)
                        try:
                            if re.fullmatch(r"\d+", branch_statement.strip()):
                                self.jump(int(branch_statement.strip()))
                            else:
                                self.execute(branch_statement, line, index)
                        except Exception as error:
                            nested = getattr(error, "basic_branch_resume", [])
                            if isinstance(nested, dict):
                                nested = [nested]
                            error.basic_branch_resume = [{
                                "statements": branch_statements,
                                "position": branch_position + 1,
                                "line": line,
                                "index": index,
                                "return_target": (None if self.branch_execution_active
                                                  else (self.pc, index + 1)),
                                "suspended": False,
                            }] + nested
                            raise
                        if state != (self.pc, self.jump_generation,
                                     self.chain_generation, self.stopped,
                                     self.returning):
                            break
            else:
                self.skip_line = True
            return
        match = re.match(r"ON\s+(.+?)\s+(GOTO|GOSUB)\s+(.+)$", text, re.I)
        if match:
            choice = int(self.number(self.eval(match.group(1)))) - 1
            targets = [int(self.number(self.eval(x))) for x in split_csv(match.group(3))]
            if 0 <= choice < len(targets):
                if match.group(2).upper() == "GOSUB":
                    if self.active_if_return_target is not None:
                        self.return_stack.append(self.active_if_return_target)
                    else:
                        self.return_stack.append((self.pc, index + 1))
                self.jump(targets[choice])
            return
        match = re.match(r"FOR\s*([A-Za-z][A-Za-z0-9]*[%$]?)\s*=\s*(.*?)\s*TO\s*(.*?)(?:\s*STEP\s*(.*))?$", text, re.I)
        if match:
            name, start, stop, step = match.groups()
            self.set(name, self.eval(start))
            loop = {"name": self.canon(name), "stop": self.eval(stop),
                    "step": self.eval(step) if step else 1.0,
                    "pc": self.pc, "index": index}
            if self.branch_execution_active:
                loop["branches"] = list(self.branch_resume_stack)
                loop["branch_position"] = self.branch_resume_stack[-1]["position"]
            self.for_stack.append(loop)
            return
        if upper.startswith("NEXT"):
            name = text[4:].strip()
            loop = None
            loop_index = len(self.for_stack) - 1
            if name:
                wanted = self.canon(name)
                for candidate_index in range(len(self.for_stack) - 1, -1, -1):
                    if self.for_stack[candidate_index]["name"] == wanted:
                        loop_index = candidate_index
                        loop = self.for_stack[candidate_index]
                        break
                if loop is not None:
                    # NEXT X may legally leave an inner FOR Y loop when the
                    # body branches directly to the outer NEXT.
                    del self.for_stack[loop_index + 1:]
            elif self.for_stack:
                loop = self.for_stack[-1]
            if loop:
                value = self.number(self.get(loop["name"])) + self.number(loop["step"])
                self.set(loop["name"], value)
                keep = value <= loop["stop"] if loop["step"] >= 0 else value >= loop["stop"]
                if keep:
                    if "branches" in loop:
                        frames = loop["branches"]
                        frames[-1]["position"] = loop["branch_position"]
                        if not any(frame is frames[-1] for frame in self.branch_resume_stack):
                            self.branch_resume_stack = list(frames)
                            self.pc = loop["pc"]
                            self.current_index = 0
                            self.resume_index = None
                            self.jump_generation += 1
                    else:
                        self.pc = loop["pc"]
                        self.resume_index = int(loop["index"]) + 1
                else:
                    self.for_stack.pop()
            return
        if upper.startswith("GOTO"):
            target = int(self.number(self.eval(text[4:].strip())))
            if self.in_function and target not in self.program:
                self.function_jump = target
                self.stopped = True
                return
            self.jump(target)
            return
        if upper.startswith("GOSUB"):
            if self.active_if_return_target is not None:
                self.return_stack.append(self.active_if_return_target)
            else:
                self.return_stack.append((self.pc, index + 1))
            self.jump(int(self.number(self.eval(text[5:].strip()))))
            return
        if upper == "RETURN":
            return_depth = len(self.return_stack)
            self.pc, self.resume_index = self.return_stack.pop()
            while (self.branch_resume_stack and
                   not self.branch_resume_stack[-1].get("suspended")):
                self.branch_resume_stack.pop()
            if (self.branch_resume_stack
                    and self.branch_resume_stack[-1].get("return_depth") == return_depth):
                self.branch_resume_stack[-1]["suspended"] = False
                self.branch_resume_stack[-1].pop("return_depth", None)
                self.resume_index = None
                self.current_index = 0
            self.returning = True
            return
        if upper in ("END", "STOP"):
            self.stopped = True
            return
        if upper.startswith("DIM"):
            declaration = text[3:].strip()
            channel_match = re.match(r"^#\s*(\d+)%?\s*,\s*", declaration, re.I)
            channel = int(channel_match.group(1)) if channel_match else None
            if channel_match:
                declaration = declaration[channel_match.end():]
            schema = []
            for item in split_csv(declaration):
                match = re.fullmatch(
                    r"([A-Za-z][A-Za-z0-9]*[%$]?)\s*\((.*?)\)"
                    r"(?:\s*=\s*(\d+)%?)?", item)
                if not match:
                    raise SyntaxError("invalid DIM declaration: %s" % item)
                name, dimensions, _ = match.groups()
                dims = tuple(int(self.number(self.eval(x))) + 1
                            for x in dimensions.split(","))
                self.array_dims[self.canon(name)] = dims
                self.arrays[self.canon(name)] = {}
                schema.append(name)
            if channel is not None:
                self.file_schemas[channel] = schema
                snapshot = self.file_snapshots.get(channel)
                if snapshot:
                    self.restore_file_arrays(channel)
            return
        if upper.startswith("READ"):
            for name in split_csv(text[4:].strip()):
                self.assign_input_value(name, self.data[self.data_pos])
                self.data_pos += 1
            return
        if upper.startswith("RESTORE"):
            self.data_pos = 0
            return
        if upper.startswith("DATA"):
            return
        if upper.startswith("DEF"):
            match = re.match(
                r"DEF\s+FN([A-Z][A-Z0-9.]*[%$]?)\s*"
                r"(?:\(\s*([^)]*)\s*\))?\s*(?:=\s*(.*))?$", text, re.I)
            if not match:
                raise SyntaxError(text)
            name, arguments, formula = match.groups()
            if formula:
                variables = [item.strip() for item in split_csv(arguments or "")]
                self.functions["FN" + name.upper()] = (variables, formula)
            else:
                self.skip_function_definition(line, index)
            return
        if upper == "FNEND":
            if self.in_function:
                self.stopped = True
            return
        if upper.startswith("PRINT") or upper.startswith("?"):
            self.print_statement(text[5:].lstrip() if upper.startswith("PRINT") else text[1:])
            return
        if upper.startswith("INPUT"):
            self.input_statement(text[5:].strip())
            return
        if upper.startswith("LET"):
            text = text[3:].strip()
        if upper.startswith("LSET"):
            text = text[4:].strip()
        if "=" in text:
            left, right = text.split("=", 1)
            value = self.eval(right)
            source = self.record_field_sources.get(self.canon(right))
            targets = split_csv(left.strip())
            for target in targets:
                self.assign_input_value(target, value)
                if source is not None and re.fullmatch(
                        r"[A-Za-z][A-Za-z0-9]*\$", target.strip()):
                    self.record_field_sources[self.canon(target)] = source
            return
        raise SyntaxError("cannot execute: %s" % statement)

    def print_statement(self, text: str):
        """Implement PRINT while preserving terminal spacing and line state.

        The output callback receives the exact text BASIC would emit.  In
        particular, a final semicolon suppresses the newline; callers must not
        replace the callback with Python's ``print`` unless they intentionally
        want to lose that distinction.
        """
        if text.upper().startswith("USING"):
            text = text[5:].lstrip()
            if text.startswith(('"', "'")):
                end = text.find(text[0], 1)
                if end >= 0:
                    template = text[1:end]
                    values = split_csv(text[end + 1:].lstrip(" ;,"))
                    rendered = [self.eval(value.strip()) for value in values]
                    fields = list(re.finditer(r"\\([^\\]*)\\|#+", template))
                    replacements = {}
                    field_index = 0
                    for value in rendered:
                        string_value = isinstance(value, str)
                        while field_index < len(fields):
                            field = fields[field_index]
                            field_is_string = field.group(1) is not None
                            field_index += 1
                            if field_is_string == string_value:
                                if field_is_string:
                                    width = field.end() - field.start()
                                    replacements[field.start()] = (
                                        field.end(), str(value).ljust(width)[:width])
                                else:
                                    replacements[field.start()] = (
                                        field.end(), format(value, ".0f").rjust(len(field.group())))
                                break
                    output_parts = []
                    position = 0
                    for start, (end, replacement) in sorted(replacements.items()):
                        output_parts.extend((template[position:start], replacement))
                        position = end
                    output_parts.append(template[position:])
                    output = "".join(output_parts)
                    self.output(output + "\n")
                    self.print_column = 0
                    return
        # Microsoft BASIC permits adjacent PRINT expressions without an
        # explicit separator, for example ``TAB(30) "TITLE"`` or
        # ``A$ "SWINGS"``. Treat those boundaries as concatenation
        # separators before parsing individual expressions.
        if re.match(r'^\s*TAB\s*\(', text, re.I):
            text = re.sub(r'(\))\s+(?=["A-Za-z0-9_$])', r'\1;', text, count=1)
        pieces, start, quoted, depth = [], 0, None, 0
        for i, char in enumerate(text):
            if char == quoted:
                quoted = None
            elif not quoted and char in "\"'":
                quoted = char
            elif not quoted and char == "(":
                depth += 1
            elif not quoted and char == ")":
                depth -= 1
            elif not quoted and depth == 0 and char in ";,":
                pieces.extend((text[start:i], char))
                start = i + 1
        pieces.append(text[start:])
        output, newline, column = "", True, self.print_column
        try:
            for piece in pieces:
                part = ""
                if piece == ";":
                    newline = False
                elif piece == ",":
                    part = " " * (14 - column % 14)
                    newline = False
                elif piece.strip():
                    self.pending_print_column = column
                    value = self.eval(piece.strip())
                    part = self.format_print_value(value)
                    newline = True
                output += part
                column = self.column_after(column, part)
        finally:
            self.pending_print_column = None
        output += "" if not newline else "\n"
        self.output(output)
        self.print_column = self.column_after(column, "" if not newline else "\n")

    @staticmethod
    def column_after(column: int, text: str) -> int:
        lines = re.split(r"[\r\n]", text)
        return len(lines[-1]) if len(lines) > 1 else column + len(text)

    @staticmethod
    def format_print_value(value) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            number = int(value) if isinstance(value, float) and value.is_integer() else value
            return (" " if number >= 0 else "") + str(number) + " "
        return str(value)

    def input_statement(self, text: str):
        """Read one or more values using Microsoft BASIC retry semantics.

        Conversion and assignment are deliberately separate.  A malformed
        response must not leave the first variables changed before BASIC asks
        the user to retry the complete input line.
        """
        prompt_text = ""
        text = text.strip()
        if text.startswith(('"', "'")):
            end = text.find(text[0], 1)
            if end < 0:
                raise SyntaxError("unterminated INPUT prompt")
            prompt_text = text[1:end]
            text = text[end + 1:].lstrip(" ;,")
        else:
            text = text.lstrip(";")
        names = split_csv(text)
        if not names or any(not name for name in names):
            raise SyntaxError("missing INPUT variable")
        prompt = prompt_text + "? "
        continuation_prompt = prompt_text + "?? "
        while True:
            raw_values = []
            current_prompt = prompt
            try:
                while len(raw_values) < len(names):
                    response = self.input(current_prompt)
                    self.print_column = 0
                    if response.strip():
                        values = split_csv(response, preserve_empty=True, single_quotes=False)
                    elif names[len(raw_values)].strip().split("(", 1)[0].rstrip().endswith("$"):
                        values = [""]
                    else:
                        values = []
                    raw_values.extend(values)
                    if len(raw_values) < len(names):
                        current_prompt = continuation_prompt
                if len(raw_values) > len(names):
                    raise ValueError("too many values")
                converted = [
                    self.parse_input_value(name, value)
                    for name, value in zip(names, raw_values)
                ]
            except (ValueError, TypeError):
                self.output("?Redo from start")
                self.print_column = self.column_after(self.print_column, "?Redo from start")
                continue
            targets = [self.array_target(name) for name in names]
            for name, target, value in zip(names, targets, converted):
                if target is None:
                    self.set(name.strip(), value)
                else:
                    key, coords = target
                    self.set_array_value(key, coords, value)
            return

    def parse_input_value(self, name: str, value: str, line_input: bool = False):
        if not line_input:
            value = value.strip()
        if name.strip().split("(", 1)[0].rstrip().endswith("$"):
            if len(value) >= 2 and value[0] == value[-1] == '"':
                return value[1:-1].replace('""', '"')
            return value
        return self.number(value)

    def assign_input_value(self, name: str, value):
        target = self.array_target(name)
        if target is None:
            self.set(name.strip(), value)
            return
        key, coords = target
        self.set_array_value(key, coords, value)


def diagnostics() -> None:
    out: list[str] = []
    runtime = BasicRuntime(out.append, lambda _: "1")
    assert runtime.eval("1+2*3") == 7
    runtime.set("SCORE", 42)
    assert runtime.get("SCORE") == 42
    assert runtime.get("SC") == 0
    runtime.load("10 ON 2 GOTO 20,30\n20 END\n30 A=7:END")
    runtime.run()
    assert runtime.get("A") == 7
    runtime.set("Q$", "ABCDE")
    runtime.set("J", 2)
    assert runtime.call("MID$", ["ABCDE", 2, 2]) == "BC"
    assert runtime.eval("MID$(Q$,J,3)") == "BCD"
    runtime.load("10 DEF FNA(X)=X^2+1\n20 A=FNA(3):END")
    runtime.run()
    assert runtime.get("A") == 10
    assert runtime.call("LEFT$", ["ABCDE", 2]) == "AB"
    print("basic.py diagnostics: OK")


def repl(stdin: TextIO | None = None, stdout: TextIO | None = None,
         stderr: TextIO | None = None) -> None:
    """Run the line-oriented BASIC environment on explicit console streams."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    command_input = lambda prompt: read_stream(stdin, prompt, stdout)
    emit = lambda text: write_stream(stdout, text)
    runtime = BasicRuntime(stdin=stdin, stdout=stdout)
    source = ""
    while True:
        try:
            line = command_input("READY. ")
        except EOFError:
            runtime.close_all_files()
            return
        command = line.strip().upper()
        if command == "EXIT":
            runtime.close_all_files()
            return
        if command == "NEW":
            source = ""
            continue
        if command == "LIST":
            emit(source)
            continue
        if command.startswith("LOAD "):
            try:
                source_path = Path(line[5:].strip().strip('"')).resolve()
                with open(source_path, encoding="utf-8") as handle:
                    source = handle.read()
                runtime.base_dir = source_path.parent
                runtime.source_name = str(source_path)
            except OSError as error:
                write_stream(stderr, "LOAD error: %s\n" % error)
            continue
        if command == "RUN":
            try:
                runtime.load(source)
                runtime.run()
            except Exception as error:
                write_stream(stderr, "Runtime error: %s\n" % error)
            continue
        if command == "CONTINUE":
            try:
                runtime.continue_run()
                emit((runtime.pause_reason or "program stopped") + "\n")
            except Exception as error:
                write_stream(stderr, "Runtime error: %s\n" % error)
            continue
        if command == "STEP":
            try:
                runtime.step()
                emit((runtime.pause_reason or "program stopped") + "\n")
                emit(runtime.debug_where() + "\n")
            except Exception as error:
                write_stream(stderr, "Runtime error: %s\n" % error)
            continue
        if command.startswith("BREAK"):
            argument = line[5:].strip()
            if not argument:
                emit("Breakpoints: %s\n" % sorted(runtime.breakpoints))
            elif argument.upper() == "CLEAR":
                runtime.breakpoints.clear()
                emit("Breakpoints cleared\n")
            else:
                try:
                    runtime.breakpoints.add(int(argument))
                    emit("Breakpoint set at %s\n" % argument)
                except ValueError as error:
                    write_stream(stderr, "BREAK error: %s\n" % error)
            continue
        if command == "WHERE":
            emit(runtime.debug_where() + "\n")
            continue
        if command == "VARS":
            emit(runtime.debug_vars() + "\n")
            continue
        if command == "ARRAYS":
            emit(runtime.debug_arrays() + "\n")
            continue
        if command == "DATA":
            emit(runtime.debug_data() + "\n")
            continue
        if command.startswith("TRACE"):
            argument = line[5:].strip().upper()
            if argument == "ON":
                runtime.enable_trace(limit=2000)
                emit("Trace enabled\n")
            elif argument == "OFF":
                runtime.disable_trace()
                emit("Trace disabled\n")
            else:
                emit(json.dumps(list(runtime.trace_events), indent=2, sort_keys=True) + "\n")
            continue
        if command == "STATE":
            emit(json.dumps(runtime.state_snapshot(), indent=2, sort_keys=True) + "\n")
            continue
        if command == "AST":
            emit(runtime.debug_ast() + "\n")
            continue
        if command.startswith("LIST"):
            argument = line[4:].strip()
            try:
                emit(runtime.debug_list(int(argument) if argument else None) + "\n")
            except ValueError as error:
                write_stream(stderr, "LIST error: %s\n" % error)
            continue
        if re.match(r"^\d+", line):
            source += line + "\n"
        else:
            try:
                runtime.execute(line, 0, 0)
            except Exception as error:
                write_stream(stderr, "Runtime error: %s\n" % error)


DEBUG_HELP = """Commands:
  STEP             execute one statement
  CONTINUE         resume until a breakpoint or stop
  BREAK [line]     set/list a line breakpoint
  BREAK CLEAR      clear all breakpoints
  WHERE            show current location and stacks
  VARS             show scalar variables
  ARRAYS           show arrays
  DATA             show DATA values and READ pointer
  TRACE [ON|OFF]   enable/disable or show buffered structured events
  STATE            show a structured runtime state snapshot
  SET target = expr set a scalar, array element, or DATA(n) value
  AST              show the current statement AST
  LIST [line]      show nearby source
  RESTART          reload and pause before the first statement
  HELP             show this help
  QUIT             leave the debugger
"""


def debug_cli(path: str, input_func: Callable[[str], str] | None = None,
              output: Callable[[str], None] | None = None,
              stdin: TextIO | None = None, stdout: TextIO | None = None,
              stderr: TextIO | None = None) -> None:
    """Run the debugger using explicit streams or injectable callbacks."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    emit = output or (lambda text: write_stream(stdout, text + "\n"))
    input_func = input_func or (lambda prompt: read_stream(stdin, prompt, stdout))
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    runtime_output = output or (
        lambda text: write_stream(stdout, text.replace("\r", ""))
    )
    runtime = BasicRuntime(output=runtime_output, input_func=input_func,
                       stdin=stdin, stdout=stdout)
    runtime.base_dir = Path(path).resolve().parent
    runtime.source_name = str(Path(path).resolve())

    def restart() -> None:
        runtime.close_all_files()
        runtime.load(source)
        runtime.paused = True
        runtime.pause_reason = "loaded; paused before first statement"

    try:
        restart()
        emit("Loaded %s" % path)
        emit(runtime.pause_reason)
        while True:
            try:
                line = input_func("DEBUG> ")
            except EOFError:
                emit("debugger exited")
                return
            command = line.strip().upper()
            if command in ("QUIT", "EXIT"):
                return
            if command == "HELP":
                emit(DEBUG_HELP.rstrip())
            elif command == "STEP":
                runtime.step()
                emit(runtime.pause_reason or "program stopped")
                emit(runtime.debug_where())
            elif command == "CONTINUE":
                runtime.continue_run()
                emit(runtime.pause_reason or "program stopped")
                emit(runtime.debug_where())
            elif command.startswith("BREAK"):
                argument = line[5:].strip()
                if not argument:
                    emit("Breakpoints: %s" % sorted(runtime.breakpoints))
                elif argument.upper() == "CLEAR":
                    runtime.breakpoints.clear()
                    emit("Breakpoints cleared")
                else:
                    try:
                        runtime.breakpoints.add(int(argument))
                        emit("Breakpoint set at %s" % argument)
                    except ValueError as error:
                        write_stream(stderr, "BREAK error: %s\n" % error)
            elif command == "WHERE":
                emit(runtime.debug_where())
            elif command == "VARS":
                emit(runtime.debug_vars())
            elif command == "ARRAYS":
                emit(runtime.debug_arrays())
            elif command == "DATA":
                emit(runtime.debug_data())
            elif command.startswith("TRACE"):
                argument = line[5:].strip().upper()
                if argument == "ON":
                    runtime.enable_trace(limit=2000)
                    emit("Trace enabled")
                elif argument == "OFF":
                    runtime.disable_trace()
                    emit("Trace disabled")
                else:
                    emit(json.dumps(list(runtime.trace_events), indent=2, sort_keys=True))
            elif command == "STATE":
                emit(json.dumps(runtime.state_snapshot(), indent=2, sort_keys=True))
            elif command.startswith("SET"):
                assignment = line[3:].strip()
                if "=" not in assignment:
                    write_stream(stderr, "SET error: expected target = expression\n")
                else:
                    target, expression = assignment.split("=", 1)
                    try:
                        emit(runtime.debug_set(target, expression))
                    except (IndexError, NameError, SyntaxError, ValueError) as error:
                        write_stream(stderr, "SET error: %s\n" % error)
            elif command == "AST":
                emit(runtime.debug_ast())
            elif command.startswith("LIST"):
                argument = line[4:].strip()
                try:
                    emit(runtime.debug_list(int(argument) if argument else None))
                except ValueError as error:
                    write_stream(stderr, "LIST error: %s\n" % error)
            elif command == "RESTART":
                restart()
                emit(runtime.pause_reason)
            else:
                emit("Unknown debugger command. Type HELP.")
    finally:
        runtime.close_all_files()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PDP-11 BASIC-PLUS programs")
    parser.add_argument("file", nargs="?")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--debug", metavar="FILE")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--time", metavar="HH:MM",
                        help="override TIME() for deterministic programs")
    parser.add_argument("--date", metavar="YYYY-MM-DD",
                        help="override DATE$ for deterministic programs")
    parser.add_argument("--trace", metavar="FILE",
                        help="write JSONL execution trace")
    parser.add_argument("--trace-limit", type=int, default=2000,
                        help="maximum buffered trace events")
    parser.add_argument("--state-dump", metavar="FILE",
                        help="write JSON runtime state when execution ends")
    args = parser.parse_args(argv)
    if args.test:
        diagnostics()
        return 0
    if args.debug:
        try:
            debug_cli(args.debug)
            return 0
        except Exception as error:
            write_stream(sys.stderr, "Error: %s\n" % error)
            return 1
    if not args.file:
        repl()
        return 0
    try:
        with open(args.file, encoding="utf-8") as handle:
            runtime = BasicRuntime()
            runtime.base_dir = Path(args.file).resolve().parent
            runtime.source_name = str(Path(args.file).resolve())
            trace_handle = open(args.trace, "w", encoding="utf-8") if args.trace else None
            if trace_handle is not None:
                runtime.enable_trace(trace_handle, args.trace_limit)
            if args.seed is not None:
                runtime.fixed_seed = args.seed
                runtime.rng.seed(args.seed)
            if args.date:
                try:
                    runtime.clock_date = datetime.date.fromisoformat(args.date)
                except ValueError:
                    parser.error("--date must be YYYY-MM-DD")
            if args.time:
                try:
                    hour, minute = (int(part) for part in args.time.split(":", 1))
                    if not 0 <= hour < 24 or not 0 <= minute < 60:
                        raise ValueError
                    runtime.clock_seconds = hour * 3600 + minute * 60
                except ValueError:
                    parser.error("--time must be HH:MM")
            runtime.load(handle.read())
            runtime.run()
            if args.state_dump:
                runtime.write_state(args.state_dump)
        return 0
    except Exception as error:
        if args.state_dump and "runtime" in locals():
            runtime.write_state(args.state_dump)
        write_stream(sys.stderr, "Error: %s\n" % error)
        return 1
    finally:
        if "runtime" in locals():
            runtime.close_all_files()
        if "trace_handle" in locals() and trace_handle is not None:
            trace_handle.close()


if __name__ == "__main__":
    sys.exit(main())
