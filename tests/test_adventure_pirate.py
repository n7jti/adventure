import datetime
import io
from pathlib import Path
import shutil
import tempfile
import unittest

from interpreter.basic import BasicRuntime


ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "adventure_pdp11"
TRACKED_OBJECTS = (2, 57, 61, 63, 64)


class CheckpointReached(BaseException):
    pass


def inventory_state(runtime):
    return {
        "holding": runtime.get("HOLDNG%"),
        "saved": runtime.eval("OTHER%(10%)"),
        "places": tuple(runtime.eval(f"PLACE%({obj}%)") for obj in TRACKED_OBJECTS),
        "named_places": tuple(
            runtime.eval(f"PLACE%({name}%)") for name in ("VASE", "PILLOW", "EGGS")
        ),
        "location": runtime.get("LOC%"),
    }


class PirateInput(io.StringIO):
    def __init__(self, commands):
        super().__init__("\n".join(commands) + "\n")
        self.runtime = None
        self.checkpoints = {}

    def readline(self, *args):
        if self.runtime is not None:
            turns = self.runtime.get("TURNS%")
            if turns in (113, 114, 129, 131, 152, 153):
                self.checkpoints[turns] = inventory_state(self.runtime)
        line = super().readline(*args)
        if not line:
            raise CheckpointReached()
        return line


class AdventurePirateTests(unittest.TestCase):
    def test_original_pirate_handoff_characterizes_stale_inventory(self):
        """The preserved source restores a stale count after the pirate steals."""
        route = (GAME / "walkthrough_350.txt").read_text(
            encoding="utf-8"
        ).splitlines()
        drop_lamp = route.index("drop lamp")
        tunnel = route.index("e", drop_lamp)
        eggs = route.index("get eggs", route.index("fee", tunnel))
        commands = ["n", *route[: eggs + 1]]
        self.assertEqual(route[tunnel - 2:tunnel + 1], ["drop lamp", "inventory", "e"])

        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp)
            for name in ("advent.bas", "advntr.bas", "advent.txt"):
                shutil.copy2(GAME / name, game / name)
            input_stream = PirateInput(commands)
            output = io.StringIO()
            runtime = BasicRuntime(stdin=input_stream, stdout=output)
            input_stream.runtime = runtime
            runtime.base_dir = game
            runtime.source_name = str(game / "advent.bas")
            runtime.clock_date = datetime.date(1978, 1, 3)
            runtime.clock_seconds = 16 * 60 * 60
            runtime.fixed_seed = 2
            runtime.rng.seed(2)
            runtime.load((game / "advent.bas").read_text(
                encoding="utf-8", errors="replace"
            ))

            handoffs = []
            execute = runtime.execute

            def trace(statement, line, index):
                if (
                    Path(runtime.source_name).name.lower() == "advntr.bas"
                    and 100 <= runtime.get("TURNS%") <= 114
                    and statement == "HOLDNG%=OTHER%(10%)"
                ):
                    turns = runtime.get("TURNS%")
                    before = inventory_state(runtime)
                    result = execute(statement, line, index)
                    handoffs.append((turns, before, inventory_state(runtime)))
                    return result
                return execute(statement, line, index)

            runtime.execute = trace
            try:
                with self.assertRaises(CheckpointReached):
                    runtime.run(max_steps=500000)
            finally:
                runtime.close_all_files()

        checkpoints = input_stream.checkpoints
        self.assertEqual(checkpoints[113]["holding"], 5)
        self.assertEqual(checkpoints[113]["saved"], 5)
        self.assertEqual(checkpoints[113]["places"], (-1, -1, -1, -1, -1))
        controls = [entry for entry in handoffs if entry[0] < 114]
        self.assertTrue(controls)
        _, control_before, control_after = controls[-1]
        self.assertEqual(control_before["holding"], control_before["saved"])
        self.assertEqual(control_after["holding"], control_before["holding"])
        theft = [entry for entry in handoffs if entry[0] == 114]
        self.assertEqual(len(theft), 1)
        _, before, after = theft[0]
        self.assertEqual(before["holding"], 1)
        self.assertEqual(before["saved"], 5)
        self.assertEqual(before["places"], (-1, 114, 114, 114, 114))
        self.assertEqual(after["holding"], 5)
        self.assertEqual(after["places"], before["places"])
        self.assertEqual(checkpoints[129]["holding"], 4)
        self.assertEqual(checkpoints[131]["location"], 99)
        self.assertEqual(checkpoints[152]["holding"], 7)
        self.assertEqual(checkpoints[152]["places"][0], -1)
        self.assertEqual(checkpoints[152]["named_places"], (-1, -1, 92))
        self.assertEqual(checkpoints[153]["named_places"], (-1, -1, 92))
        text = output.getvalue()
        self.assertIn("He snatches your treasure", text)
        self.assertIn("You're not carrying anything.", text)
        self.assertIn("Something you're carrying won't fit", text)
        self.assertIn("You can't carry anything more.", text)


if __name__ == "__main__":
    unittest.main()
