import json
import tempfile
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime


class DebugDiagnosticsTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
