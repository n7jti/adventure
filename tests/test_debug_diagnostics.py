import json
import io
import tempfile
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime, debug_cli


class DebugDiagnosticsTest(unittest.TestCase):
    def test_debugger_reports_pending_if_branch_statement(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN A%=1%:GOSUB 100:B%=2%\n"
            "20 END\n"
            "100 RETURN\n"
        )
        runtime.step()
        self.assertEqual(runtime.location(), (10, 0))
        self.assertIn("A%=1%", runtime.debug_where())
        self.assertIn("A%", runtime.debug_ast())
        runtime.step()
        self.assertEqual(runtime.location(), (10, 0))
        self.assertIn("GOSUB 100", runtime.debug_where())

    def test_debugger_set_accepts_integer_scalar_and_array(self):
        runtime = BasicRuntime()
        runtime.load("10 DIM A%(2%)\n20 END\n")
        runtime.run()
        runtime.debug_set("SCORE%", "5.9")
        runtime.debug_set("A%(1%)", "-3.8")
        self.assertEqual(runtime.get("SCORE%"), 5)
        self.assertEqual(runtime.arrays["A%"][(1,)], -3)

    def test_trace_records_execution_and_jumps(self):
        runtime = BasicRuntime()
        runtime.enable_trace(limit=20)
        runtime.load("10 A=1:GOTO 30\n20 A=2\n30 END")
        runtime.run()
        events = list(runtime.trace_events)
        self.assertEqual(events[0]["event"], "execute")
        self.assertTrue(any(event["event"] == "jump"
                            and event["target"] == 30 for event in events))

    def test_state_snapshot_is_json_serializable(self):
        runtime = BasicRuntime()
        runtime.load("10 END")
        runtime.set("ANSWER", 42)
        snapshot = runtime.state_snapshot()
        encoded = json.dumps(snapshot)
        self.assertIn('"ANSWER"', encoded)
        self.assertEqual(snapshot["errors"]["err"], 0)

    def test_cli_state_dump_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "failure.bas"
            state = Path(directory) / "state.json"
            source.write_text("10 A=UNKNOWN(1)\n", encoding="utf-8")
            runtime = BasicRuntime()
            runtime.load(source.read_text(encoding="utf-8"))
            try:
                runtime.run()
            except RuntimeError:
                pass
            runtime.write_state(state)
            snapshot = json.loads(state.read_text(encoding="utf-8"))
            self.assertIn("last_detail", snapshot["errors"])

    def test_debugger_uses_source_directory_and_supplied_streams(self):
        with tempfile.TemporaryDirectory() as directory:
            source_dir = Path(directory) / "source"
            source_dir.mkdir()
            source = source_dir / "program.bas"
            source.write_text(
                '10 OPEN "KB:" FOR INPUT AS FILE 1%\n'
                "20 INPUT #1%, VALUE$\n"
                '30 OPEN "result.txt" FOR OUTPUT AS FILE 2%\n'
                "40 PRINT #2%, VALUE$\n"
                "50 CLOSE 2%:END\n",
                encoding="utf-8",
            )
            stdin = io.StringIO("CONTINUE\nkeyboard input\nQUIT\n")
            stdout = io.StringIO()
            debug_cli(str(source), stdin=stdin, stdout=stdout,
                      stderr=io.StringIO())
            self.assertEqual(
                (source_dir / "result.txt").read_text(encoding="utf-8"),
                "keyboard input\n",
            )


if __name__ == "__main__":
    unittest.main()
