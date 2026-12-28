import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import interpreter.basic as basic
from interpreter.basic import BasicRuntime, debug_cli


class ReviewControlTest(unittest.TestCase):
    def test_repl_load_uses_loaded_program_directory_for_relative_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            program_dir = root / "program"
            other_dir = root / "other"
            program_dir.mkdir()
            other_dir.mkdir()
            (program_dir / "data.txt").write_text("loaded\n", encoding="utf-8")
            source = program_dir / "program.bas"
            source.write_text(
                '10 OPEN "data.txt" FOR INPUT AS FILE 1%\n'
                "20 INPUT #1%, VALUE$:PRINT VALUE$:CLOSE 1%:END\n",
                encoding="utf-8",
            )
            stdin = io.StringIO(
                "LOAD %s\nRUN\nEXIT\n" % source
            )
            stdout = io.StringIO()
            stderr = io.StringIO()
            with mock.patch.object(basic.Path, "cwd", return_value=other_dir):
                basic.repl(stdin, stdout, stderr)
            self.assertIn("loaded", stdout.getvalue())
            self.assertEqual(stderr.getvalue(), "")

    def test_repl_exit_closes_open_record_channels(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "program.bas"
            output = root / "records.dat"
            source.write_text(
                '10 OPEN "records.dat" FOR OUTPUT AS FILE 1%\n'
                "20 FIELD #1%,4% AS VALUE$\n"
                '30 VALUE$="ABCD":PUT #1%,RECORD 1%:END\n',
                encoding="utf-8",
            )
            stdin = io.StringIO("LOAD %s\nRUN\nEXIT\n" % source)
            with mock.patch.object(basic.Path, "cwd", return_value=root):
                basic.repl(stdin, io.StringIO(), io.StringIO())
            self.assertEqual(output.read_bytes(), b"ABCD")

    def test_chain_in_function_unwinds_to_new_program_and_target_line(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "first.bas").write_text(
                "10 X%=7%\n"
                "20 DUM%=FNF%(100%)\n"
                "30 OLD%=99%\n"
                "40 END\n"
                "100 DEF FNF%(N%)\n"
                '110 CHAIN "second" LIN% N%\n'
                "120 FNEND\n",
                encoding="utf-8",
            )
            (root / "second.bas").write_text(
                "100 X%=X%+1%\n"
                "110 Y%=X%\n"
                "120 END\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime(stdout=io.StringIO())
            runtime.base_dir = root
            runtime.load((root / "first.bas").read_text(encoding="utf-8"))
            runtime.run(max_steps=50)

            self.assertEqual(runtime.get("Y%"), 8)
            self.assertEqual(runtime.get("OLD%"), 0)
            self.assertFalse(runtime.in_function)
            self.assertEqual(runtime.return_stack, [])
            self.assertEqual(runtime.location(), (None, 0))

    def test_chain_target_error_unwinds_function_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "first.bas").write_text(
                "10 X%=FNF%()\n"
                "20 END\n"
                "100 DEF FNF%()\n"
                '110 CHAIN "missing" LIN% 999%\n'
                "120 FNEND\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load((root / "first.bas").read_text(encoding="utf-8"))

            with self.assertRaises((FileNotFoundError, RuntimeError)):
                runtime.run(max_steps=50)

            self.assertFalse(runtime.in_function)
            self.assertEqual(runtime.return_stack, [])
            self.assertEqual(runtime.location()[0], 10)

    def test_chain_target_program_error_handler_runs_outside_function(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "first.bas").write_text(
                "10 DUM%=FNF%()\n"
                "20 OLD%=99%\n"
                "30 END\n"
                "100 DEF FNF%()\n"
                '110 CHAIN "second" LIN% 10%\n'
                "120 FNEND\n",
                encoding="utf-8",
            )
            (root / "second.bas").write_text(
                "10 ON ERROR GOTO 100\n"
                "20 A%=UNKNOWN(1%)\n"
                "30 OLD%=88%\n"
                "40 END\n"
                "100 E%=ERR:L%=ERL:C%=7%:END\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load((root / "first.bas").read_text(encoding="utf-8"))
            runtime.run(max_steps=50)

            self.assertFalse(runtime.in_function)
            self.assertEqual(runtime.return_stack, [])
            self.assertEqual(runtime.get("C%"), 7)
            self.assertEqual(runtime.get("OLD%"), 0)
            self.assertEqual(runtime.location(), (None, 0))

    def test_chain_inside_expression_does_not_resume_stale_assignment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "first.bas").write_text(
                "10 X%=3%\n"
                "20 Y%=FNF%()+99%\n"
                "30 END\n"
                "100 DEF FNF%()\n"
                '110 CHAIN "second"\n'
                "120 FNEND\n",
                encoding="utf-8",
            )
            (root / "second.bas").write_text(
                "10 Y%=X%\n"
                "20 END\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load((root / "first.bas").read_text(encoding="utf-8"))
            runtime.run(max_steps=50)

            self.assertEqual(runtime.get("Y%"), 3)
            self.assertFalse(runtime.in_function)
            self.assertEqual(runtime.location(), (None, 0))

    def test_chain_from_print_expression_unwinds_to_new_program(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "second.bas").write_text(
                "10 RESULT%=7%:END\n", encoding="utf-8"
            )
            output = io.StringIO()
            runtime = BasicRuntime(stdout=output)
            runtime.base_dir = root
            runtime.load(
                "10 PRINT FNF%()\n"
                "20 OLD%=1%:END\n"
                "100 DEF FNF%()\n"
                '110 CHAIN "second"\n'
                "120 FNEND\n"
            )
            runtime.run(max_steps=50)
            self.assertTrue(runtime.stopped)
            self.assertEqual(runtime.get("RESULT%"), 7)
            self.assertEqual(runtime.get("OLD%"), 0)
            self.assertEqual(output.getvalue(), "")

    def test_chain_from_later_function_statement_starts_target_at_statement_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "second.bas").write_text(
                "10 RESULT%=7%:END\n", encoding="utf-8"
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load(
                "10 DUM%=FNF%():END\n"
                "100 DEF FNF%()\n"
                '110 TEMP%=1%:CHAIN "second"\n'
                "120 FNEND\n"
            )
            runtime.run()
            self.assertEqual(runtime.get("RESULT%"), 7)

    def test_function_in_top_level_chain_target_returns_to_target_program(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "second.bas").write_text(
                "10 X%=FNF%()\n"
                "20 Y%=X%:END\n"
                "100 DEF FNF%()\n"
                "110 FNF%=7%\n"
                "120 FNEND\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load('10 CHAIN "second"\n')
            runtime.run(max_steps=100)
            self.assertEqual(runtime.get("Y%"), 7)

    def test_failed_chain_preserves_error_handler_and_caller_source(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = BasicRuntime()
            runtime.base_dir = Path(directory)
            runtime.source_name = str(Path(directory) / "first.bas")
            runtime.load(
                '10 ON ERROR GOTO 100\n20 CHAIN "missing"\n30 END\n'
                "100 A%=FNF%():B%=A%:END\n"
                "200 DEF FNF%()\n210 FNF%=7%\n220 FNEND\n"
            )
            runtime.run(max_steps=100)
            self.assertEqual(runtime.get("B%"), 7)
            self.assertFalse(runtime.chain_active)
            self.assertEqual(Path(runtime.source_name).name, "first.bas")

    def test_nested_functions_unwind_fully_on_chain(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "first.bas").write_text(
                "10 X%=3%\n"
                "20 Y%=FNOUT%()\n"
                "30 END\n"
                "100 DEF FNOUT%()\n"
                "110 FNOUT%=FNIN%()\n"
                "120 FNEND\n"
                "200 DEF FNIN%()\n"
                '210 CHAIN "second"\n'
                "220 FNEND\n",
                encoding="utf-8",
            )
            (root / "second.bas").write_text(
                "10 Y%=X%\n"
                "20 END\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load((root / "first.bas").read_text(encoding="utf-8"))
            runtime.run(max_steps=100)

            self.assertEqual(runtime.get("Y%"), 3)
            self.assertFalse(runtime.in_function)
            self.assertEqual(runtime.return_stack, [])
            self.assertEqual(runtime.location(), (None, 0))

    def test_repeated_chain_from_function_does_not_grow_control_stacks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "one.bas").write_text(
                "10 DUM%=FNF%()\n"
                "20 END\n"
                "100 DEF FNF%()\n"
                '110 CHAIN "two"\n'
                "120 FNEND\n",
                encoding="utf-8",
            )
            (root / "two.bas").write_text(
                "10 N%=N%+1%\n"
                "20 IF N%>=300% THEN DONE%=1%:END\n"
                "30 DUM%=FNG%()\n"
                "40 END\n"
                "100 DEF FNG%()\n"
                '110 CHAIN "two"\n'
                "120 FNEND\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load((root / "one.bas").read_text(encoding="utf-8"))
            runtime.run(max_steps=2000)

            self.assertEqual(runtime.get("DONE%"), 1)
            self.assertEqual(runtime.get("N%"), 300)
            self.assertFalse(runtime.in_function)
            self.assertEqual(runtime.return_stack, [])
            self.assertEqual(runtime.for_stack, [])
            self.assertTrue(runtime.stopped)

    def test_bare_resume_retries_the_failing_statement(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 50\n"
            "20 C%=0%:A%=1%/C%\n"
            "30 D%=99%\n"
            "40 END\n"
            "50 C%=1%:RESUME\n"
        )
        runtime.run(max_steps=50)

        self.assertEqual(runtime.get("C%"), 1)
        self.assertEqual(runtime.get("A%"), 1)
        self.assertEqual(runtime.get("D%"), 99)

    def test_resume_next_skips_only_failing_statement(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 100\n"
            "20 A%=1%/0%:B%=7%\n"
            "30 END\n"
            "100 RESUME NEXT\n"
        )
        runtime.run(max_steps=50)
        self.assertTrue(runtime.stopped)
        self.assertEqual(runtime.get("B%"), 7)

    def test_resume_next_continues_selected_branch(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 100\n"
            "20 IF 1% THEN A%=1%/0%:B%=7% ELSE B%=9%\n"
            "30 C%=B%:END\n"
            "100 RESUME NEXT\n"
        )
        runtime.run(max_steps=50)
        self.assertTrue(runtime.stopped)
        self.assertEqual(runtime.get("B%"), 7)
        self.assertEqual(runtime.get("C%"), 7)
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_resume_line_discards_failed_branch(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 100\n"
            "20 IF 1% THEN A%=1%/0%:B%=7% ELSE B%=9%\n"
            "30 END\n"
            "100 RESUME 200\n"
            "200 C%=1%:END\n"
        )
        runtime.run(max_steps=50)
        self.assertEqual(runtime.get("B%"), 0)
        self.assertEqual(runtime.get("C%"), 1)
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_resume_line_preserves_outer_gosub_continuation(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 200\n"
            "20 IF 1% THEN GOSUB 100:X%=5% ELSE X%=9%\n"
            "30 END\n"
            "100 IF 1% THEN A%=1%/0%:B%=7% ELSE B%=9%\n"
            "110 RETURN\n"
            "200 RESUME 110\n"
        )
        runtime.run(max_steps=50)
        self.assertTrue(runtime.stopped)
        self.assertEqual(runtime.get("B%"), 0)
        self.assertEqual(runtime.get("X%"), 5)
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_chain_line_expression_uses_caller_functions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "second.bas").write_text(
                "10 RESULT%=1%:END\n20 RESULT%=2%:END\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load(
                "10 DEF FNLINE%=20%\n"
                '20 CHAIN "second" LIN% FNLINE%\n'
            )
            runtime.run(max_steps=50)
            self.assertEqual(runtime.get("RESULT%"), 2)

    def test_undefined_chain_line_is_caught_by_caller_error_handler(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "second.bas").write_text(
                "10 RESULT%=1%:END\n", encoding="utf-8"
            )
            for chain_statement in (
                'CHAIN "second" LIN% 999%',
                "RESULT%=FNF%()",
            ):
                with self.subTest(statement=chain_statement):
                    runtime = BasicRuntime()
                    runtime.base_dir = root
                    runtime.source_name = str(root / "first.bas")
                    runtime.load(
                        "10 ON ERROR GOTO 100\n"
                        f"20 {chain_statement}\n"
                        "30 END\n"
                        "100 HANDLED%=1%:END\n"
                        "200 DEF FNF%()\n"
                        '210 CHAIN "second" LIN% 999%\n'
                        "220 FNEND\n"
                    )
                    runtime.run(max_steps=50)
                    self.assertTrue(runtime.stopped)
                    self.assertEqual(runtime.get("HANDLED%"), 1)
                    self.assertEqual(Path(runtime.source_name).name, "first.bas")
                    self.assertFalse(runtime.chain_active)

    def test_invalid_chain_source_preserves_caller_program_and_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for source in (
                '10 PRINT "unterminated\n',
                "10 DIM #1%, A%(3%)\n20 DIM #1%, BAD\n",
            ):
                with self.subTest(source=source):
                    (root / "second.bas").write_text(source, encoding="utf-8")
                    runtime = BasicRuntime()
                    runtime.base_dir = root
                    runtime.source_name = str(root / "first.bas")
                    runtime.load(
                        "10 DIM A%(2%):A%(1%)=9%:DATA 17%\n"
                        "20 ON ERROR GOTO 100\n"
                        '30 CHAIN "second"\n'
                        "40 END\n"
                        "100 READ VALUE%:END\n"
                    )
                    runtime.run(max_steps=50)
                    self.assertTrue(runtime.stopped)
                    self.assertEqual(runtime.get("VALUE%"), 17)
                    self.assertEqual(runtime.eval("A%(1%)"), 9)
                    self.assertEqual(runtime.array_dims["A%"], (3,))
                    self.assertEqual(Path(runtime.source_name).name, "first.bas")
                    self.assertFalse(runtime.chain_active)

    def test_step_and_budget_count_jumps_and_error_transfers(self):
        runtime = BasicRuntime()
        runtime.load("10 GOTO 20\n20 A%=1%:END\n")
        runtime.step()
        self.assertEqual(runtime.location(), (20, 0))
        self.assertEqual(runtime.get("A%"), 0)
        runtime.continue_run()
        self.assertEqual(runtime.get("A%"), 1)

        loop = BasicRuntime()
        loop.load("10 GOTO 10\n")
        loop.run(max_steps=5)
        self.assertTrue(loop.paused)
        self.assertEqual(loop.location(), (10, 0))

        error_loop = BasicRuntime()
        error_loop.load(
            "10 ON ERROR GOTO 100\n20 A%=1%/0%\n"
            "100 RESUME 20\n"
        )
        error_loop.run(max_steps=5)
        self.assertTrue(error_loop.paused)

    def test_nested_if_else_across_separators_binds_nearest_else(self):
        cases = (
            (0, 0, 4, 4),
            (1, 0, 3, 3),
            (1, 1, 1, 2),
        )
        for outer, inner, expected_a, expected_b in cases:
            with self.subTest(outer=outer, inner=inner):
                runtime = BasicRuntime()
                runtime.load(
                    "10 IF C% THEN IF D% THEN A%=1%:B%=2% "
                    "ELSE A%=3%:B%=3% ELSE A%=4%:B%=4%\n"
                    "20 END\n"
                )
                runtime.set("C%", outer)
                runtime.set("D%", inner)
                runtime.run(max_steps=20)
                self.assertEqual(runtime.get("A%"), expected_a)
                self.assertEqual(runtime.get("B%"), expected_b)

    def test_gosub_in_selected_if_branch_returns_to_remaining_branch(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF C% THEN A%=1%:GOSUB 100:B%=2% ELSE A%=3%:B%=4%\n"
            "20 END\n"
            "100 C%=C%+10%:RETURN\n"
        )
        runtime.set("C%", 1)
        runtime.run(max_steps=20)

        self.assertEqual(runtime.get("A%"), 1)
        self.assertEqual(runtime.get("B%"), 2)
        self.assertEqual(runtime.get("C%"), 11)
        self.assertEqual(runtime.return_stack, [])

    def test_gosub_selected_branch_continuation_reaches_next_line(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN GOSUB 100:B%=2% ELSE B%=4%\n"
            "20 C%=B%:END\n"
            "100 RETURN\n"
        )
        runtime.run(max_steps=20)

        self.assertEqual(runtime.get("B%"), 2)
        self.assertEqual(runtime.get("C%"), 2)

    def test_selected_branch_on_last_line_runs_to_completion(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 GOTO 100\n"
            "20 X%=1%:RETURN\n"
            "100 IF 1% THEN GOSUB 20:B%=2% ELSE B%=9%\n"
        )
        runtime.run(max_steps=50)
        self.assertEqual(runtime.get("X%"), 1)
        self.assertEqual(runtime.get("B%"), 2)
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_gosub_subroutine_over_1000_statements_has_no_step_cap(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 GOSUB 100\n"
            "20 A%=7%:END\n"
            "100 FOR I%=1% TO 1201%\n"
            "110 NEXT I%\n"
            "120 RETURN\n"
        )
        runtime.run(max_steps=5000)

        self.assertEqual(runtime.get("I%"), 1202)
        self.assertEqual(runtime.get("A%"), 7)
        self.assertEqual(runtime.return_stack, [])

    def test_gosub_subroutine_goto_or_end_does_not_force_branch_remainder(self):
        goto_runtime = BasicRuntime()
        goto_runtime.load(
            "10 IF 1% THEN GOSUB 100:B%=2%\n"
            "20 C%=9%:END\n"
            "100 GOTO 120\n"
            "120 END\n"
        )
        goto_runtime.run(max_steps=50)
        self.assertEqual(goto_runtime.get("B%"), 0)
        self.assertEqual(goto_runtime.get("C%"), 0)

        end_runtime = BasicRuntime()
        end_runtime.load(
            "10 IF 1% THEN GOSUB 100:B%=2%\n"
            "20 C%=9%:END\n"
            "100 END\n"
        )
        end_runtime.run(max_steps=50)
        self.assertEqual(end_runtime.get("B%"), 0)
        self.assertEqual(end_runtime.get("C%"), 0)

    def test_nested_gosub_branch_continuations_resume_in_order(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN GOSUB 100:A%=2% ELSE A%=4%\n"
            "20 B%=A%:END\n"
            "100 IF 1% THEN GOSUB 200:C%=3%\n"
            "110 RETURN\n"
            "200 D%=C%+1%:RETURN\n"
        )
        runtime.run(max_steps=100)

        self.assertEqual(runtime.get("C%"), 3)
        self.assertEqual(runtime.get("D%"), 1)
        self.assertEqual(runtime.get("A%"), 2)
        self.assertEqual(runtime.get("B%"), 2)
        self.assertEqual(runtime.return_stack, [])

    def test_function_call_inside_branch_does_not_consume_branch_continuation(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN A%=FNF%():GOSUB 100:B%=A% ELSE B%=99%\n"
            "20 C%=B%:END\n"
            "100 RETURN\n"
            "200 DEF FNF%()\n"
            "210 FNF%=7%\n"
            "220 FNEND\n"
        )
        runtime.run(max_steps=100)
        self.assertEqual(runtime.get("B%"), 7)
        self.assertEqual(runtime.get("C%"), 7)

    def test_nested_subroutine_return_does_not_resume_outer_branch_early(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN GOSUB 100:A%=1% ELSE A%=9%\n"
            "20 X%=B%:END\n"
            "100 GOSUB 200:B%=A%+1%:RETURN\n"
            "200 N%=1%:RETURN\n"
        )
        runtime.run(max_steps=100)
        self.assertEqual(runtime.get("A%"), 1)
        self.assertEqual(runtime.get("B%"), 1)
        self.assertEqual(runtime.get("X%"), 1)

    def test_goto_from_branch_discards_its_continuation(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF I%<3% THEN GOSUB 100:I%=I%+1%:GOTO 10 ELSE END\n"
            "100 RETURN\n"
        )
        runtime.run(max_steps=100)
        self.assertEqual(runtime.get("I%"), 3)
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_bare_resume_in_selected_branch_retries_only_failing_statement(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 50\n"
            "20 IF 1% THEN X%=X%+1%:Z%=0%:A%=1%/Z%:B%=2%\n"
            "30 C%=A%:END\n"
            "50 Z%=1%:RESUME\n"
        )
        runtime.run(max_steps=50)

        self.assertEqual(runtime.get("X%"), 1)
        self.assertEqual(runtime.get("Z%"), 1)
        self.assertEqual(runtime.get("A%"), 1)
        self.assertEqual(runtime.get("B%"), 2)
        self.assertEqual(runtime.get("C%"), 1)

    def test_debugger_closes_files_on_quit(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "quit.bas"
            source.write_text(
                '10 OPEN "output.txt" FOR OUTPUT AS FILE 1%\n'
                '20 PRINT #1%, "flushed"\n'
                "30 END\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.close_all_files = mock.Mock(wraps=runtime.close_all_files)
            try:
                with mock.patch.object(basic, "BasicRuntime", return_value=runtime):
                    debug_cli(str(source), stdin=io.StringIO("CONTINUE\nQUIT\n"),
                              stdout=io.StringIO(), stderr=io.StringIO())

                runtime.close_all_files.assert_called()
                self.assertEqual(runtime.files, {})
                self.assertEqual((Path(directory) / "output.txt").read_text(
                    encoding="utf-8"), "flushed\n")
            finally:
                runtime.close_all_files()

    def test_debugger_closes_files_on_eof(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "eof.bas"
            source.write_text(
                '10 OPEN "output.txt" FOR OUTPUT AS FILE 1%\n'
                "20 END\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.close_all_files = mock.Mock(wraps=runtime.close_all_files)
            try:
                with mock.patch.object(basic, "BasicRuntime", return_value=runtime):
                    debug_cli(str(source), stdin=io.StringIO("CONTINUE\n"),
                              stdout=io.StringIO(), stderr=io.StringIO())

                runtime.close_all_files.assert_called()
                self.assertEqual(runtime.files, {})
            finally:
                runtime.close_all_files()

    def test_debugger_closes_files_on_exception(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "exception.bas"
            source.write_text(
                '10 OPEN "output.txt" FOR OUTPUT AS FILE 1%\n'
                "20 A%=UNKNOWN(1%)\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.close_all_files = mock.Mock(wraps=runtime.close_all_files)
            try:
                with mock.patch.object(basic, "BasicRuntime", return_value=runtime):
                    with self.assertRaises((RuntimeError, NameError, SyntaxError)):
                        debug_cli(str(source), stdin=io.StringIO("CONTINUE\n"),
                                  stdout=io.StringIO(), stderr=io.StringIO())

                runtime.close_all_files.assert_called()
                self.assertEqual(runtime.files, {})
            finally:
                runtime.close_all_files()

    def test_debugger_restart_closes_before_reloading_and_clears_arrays(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "restart.bas"
            source.write_text(
                "10 DIM A%(2%)\n"
                "20 A%(1%)=7%\n"
                '30 OPEN "output.txt" FOR OUTPUT AS FILE 1%\n'
                '40 PRINT #1%, "restart"\n'
                "50 END\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            events = []
            original_load = runtime.load
            original_close = runtime.close_all_files

            def load(text, preserve_state=False):
                events.append("load")
                return original_load(text, preserve_state)

            def close():
                events.append("close")
                return original_close()

            runtime.load = load
            runtime.close_all_files = close
            try:
                with mock.patch.object(basic, "BasicRuntime", return_value=runtime):
                    debug_cli(str(source),
                              stdin=io.StringIO("CONTINUE\nRESTART\nQUIT\n"),
                              stdout=io.StringIO(), stderr=io.StringIO())

                close_count = events.count("close")
                self.assertGreaterEqual(close_count, 1)
                close_index = events.index("close")
                load_index = events.index("load", close_index)
                self.assertLess(close_index, load_index)
                self.assertEqual(runtime.files, {})
                self.assertEqual(runtime.get("A%"), 0)
                self.assertEqual((Path(directory) / "output.txt").read_text(
                    encoding="utf-8"), "restart\n")
            finally:
                original_close()


if __name__ == "__main__":
    unittest.main()
