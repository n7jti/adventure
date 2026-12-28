import datetime
import io
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime


FIXTURES = Path(__file__).resolve().parents[1] / "adventure_pdp11"
WALKTHROUGH = FIXTURES.parent / "walkthrough" / "walkthrough_350.txt"


class CheckpointReached(BaseException):
    pass


class CheckpointInput(io.StringIO):
    def __init__(self, commands):
        super().__init__("\n".join(commands) + "\n")
        self.states = []
        self.runtime = None

    def readline(self, *args):
        line = super().readline(*args)
        runtime = self.runtime
        self.states.append({
            "source": Path(runtime.source_name).name.lower(),
            "location": runtime.eval("LOC%"),
            "turns": runtime.eval("TURNS%"),
            "lamp_place": runtime.eval("PLACE%(LAMP%)"),
            "lamp_status": runtime.eval("PROP%(LAMP%)"),
            "limit": runtime.eval("LIMIT%"),
        })
        if not line:
            raise CheckpointReached()
        return line


class AdventureStartupTest(unittest.TestCase):
    def test_sing_to_bird_keeps_game_running(self):
        route = [
            "n", "house", "get keys", "get lamp", "get food", "get bottle",
            "xyzzy", "on lamp", "get rod", "e", "get cage", "pit", "e",
            "get bird", "sing", "sing to bird", "sing song", "look",
        ]
        for fixtures in (FIXTURES, FIXTURES.parent / "adventure_pdp11_patched"):
            with self.subTest(fixtures=fixtures.name), tempfile.TemporaryDirectory() as directory:
                workdir = Path(directory)
                for name in ("advent.bas", "advntr.bas", "advent.txt"):
                    shutil.copy2(fixtures / name, workdir / name)
                commands = CheckpointInput(route)
                output = io.StringIO()
                runtime = BasicRuntime(stdin=commands, stdout=output)
                commands.runtime = runtime
                runtime.base_dir = workdir
                runtime.source_name = str(workdir / "advent.bas")
                runtime.clock_date = datetime.date(1978, 1, 3)
                runtime.clock_seconds = 16 * 60 * 60
                runtime.fixed_seed = 2
                runtime.rng.seed(2)
                runtime.load((workdir / "advent.bas").read_text(
                    encoding="utf-8", errors="replace"
                ))
                try:
                    with self.assertRaises(CheckpointReached):
                        runtime.run(max_steps=250000)
                    text = output.getvalue()
                    self.assertEqual(len(commands.states), len(route) + 1, text)
                    self.assertIn("you cannot catch it.", text)
                    self.assertIn("SING what", text)
                    self.assertIn('Okay, "TO BIRD".', text)
                    self.assertIn('Okay, "SONG".', text)
                    self.assertGreaterEqual(
                        text.count("A cheerful little bird is sitting here singing."), 2
                    )
                    self.assertNotIn("Sorry, no adventures now.", text)
                finally:
                    runtime.close_all_files()

    def test_first_five_game_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            workdir = Path(directory)
            for name in ("advent.bas", "advntr.bas", "advent.txt"):
                shutil.copy2(FIXTURES / name, workdir / name)
            commands = CheckpointInput(
                ["n", "house", "get lamp", "xyzzy", "on lamp", "e"]
            )
            output = io.StringIO()
            runtime = BasicRuntime(stdin=commands, stdout=output)
            commands.runtime = runtime
            runtime.base_dir = workdir
            runtime.source_name = str(workdir / "advent.bas")
            runtime.clock_date = datetime.date(1978, 1, 3)
            runtime.clock_seconds = 16 * 60 * 60
            runtime.fixed_seed = 1
            runtime.rng.seed(1)
            runtime.load((workdir / "advent.bas").read_text(
                encoding="utf-8", errors="replace"
            ))
            try:
                with self.assertRaises(CheckpointReached):
                    runtime.run(max_steps=250000)
                states = commands.states[1:]
                self.assertEqual([state["source"] for state in states],
                                 ["advntr.bas"] * 6)
                self.assertEqual([state["location"] for state in states],
                                 [1, 3, 3, 11, 11, 10])
                self.assertEqual([state["turns"] for state in states],
                                 [0, 1, 2, 3, 4, 5])
                self.assertEqual(states[0]["lamp_place"], 3)
                self.assertEqual(states[2]["lamp_place"], -1)
                self.assertEqual(states[4]["lamp_status"], 1)
                self.assertGreater(states[-1]["limit"], 0)
                text = output.getvalue()
                text = text.replace("\r\n", "\n")
                self.assertEqual(text.count("Initializing..."), 1)
                self.assertIn(
                    "Welcome to ADVENTURE!!  Would you like instructions? \n",
                    text,
                )
                self.assertIn(
                    "small brick building.\nAround you is a forest.",
                    text,
                )
                self.assertIn(
                    "building and\ndown a gully.",
                    text,
                )
                self.assertNotIn("building.Around", text)
                self.assertNotIn("anddown", text)
                self.assertIn("You are inside a building", text)
                self.assertIn("Your lamp is now on.", text)
                self.assertIn("crawling over cobbles", text)
                self.assertNotIn("Fatal error", text)
            finally:
                runtime.close_all_files()
            self.assertFalse((workdir / "ADVENT.CPY").exists())
            self.assertFalse((workdir / "ADVENT.DAT").exists())
            self.assertTrue((workdir / "ADVENT.CPY.json").exists())
            self.assertTrue((workdir / "ADVENT.DAT.json").exists())

    def test_walkthrough_reaches_100_points(self):
        route = WALKTHROUGH.read_text(
            encoding="utf-8"
        ).splitlines()
        route = route[:route.index("drop gold") + 1]
        self.assertEqual(len(route), 37)

        with tempfile.TemporaryDirectory() as directory:
            workdir = Path(directory)
            for name in ("advent.bas", "advntr.bas", "advent.txt"):
                shutil.copy2(FIXTURES / name, workdir / name)
            commands = CheckpointInput(["n", *route, "score", "no"])
            output = io.StringIO()
            runtime = BasicRuntime(stdin=commands, stdout=output)
            commands.runtime = runtime
            runtime.base_dir = workdir
            runtime.source_name = str(workdir / "advent.bas")
            runtime.clock_date = datetime.date(1978, 1, 3)
            runtime.clock_seconds = 16 * 60 * 60
            runtime.fixed_seed = 2
            runtime.rng.seed(2)
            runtime.load((workdir / "advent.bas").read_text(
                encoding="utf-8", errors="replace"
            ))
            try:
                try:
                    runtime.run(max_steps=250000)
                except CheckpointReached:
                    pass
                except Exception as error:
                    self.fail(f"Game failed: {error!r}\n{output.getvalue()}")
                else:
                    self.fail(f"Game ended before the next prompt\n{output.getvalue()}")

                text = output.getvalue()
                diagnostic = f"Prompt states: {commands.states!r}\nTranscript:\n{text}"
                self.assertEqual(len(commands.states), len(route) + 4, diagnostic)
                self.assertEqual(
                    [state["source"] for state in commands.states[1:]],
                    ["advntr.bas"] * (len(route) + 3),
                    diagnostic,
                )
                self.assertEqual(
                    [state["turns"] for state in commands.states[1:-2]],
                    list(range(len(route) + 1)),
                    diagnostic,
                )
                self.assertEqual(
                    [state["turns"] for state in commands.states[-2:]],
                    [len(route) + 1] * 2,
                    diagnostic,
                )
                score = re.search(
                    r"If you were to quit now, you would score\s+(\d+)"
                    r"\s+out of a possible\s+350\b",
                    text,
                )
                self.assertIsNotNone(score, diagnostic)
                self.assertGreaterEqual(int(score.group(1)), 100, diagnostic)
                self.assertIn("Do you indeed wish to quit now?", text, diagnostic)
                self.assertEqual(commands.states[-1]["location"], 3, diagnostic)
                self.assertEqual(runtime.eval("NUMDIE%"), 0, diagnostic)
                for treasure in (50, 52, 53, 54, 60):
                    self.assertEqual(runtime.eval(f"PLACE%({treasure}%)"), 3, diagnostic)
                    self.assertEqual(runtime.eval(f"PROP%({treasure}%)"), 0, diagnostic)
                for failure in ("Fatal error", "I see no ", "I don't know that word", "What?"):
                    self.assertNotIn(failure, text, diagnostic)
            finally:
                runtime.close_all_files()

    def test_walkthrough_oils_door(self):
        route = WALKTHROUGH.read_text(
            encoding="utf-8"
        ).splitlines()
        route = route[:route.index("oil door") + 1]
        with tempfile.TemporaryDirectory() as directory:
            workdir = Path(directory)
            for name in ("advent.bas", "advntr.bas", "advent.txt"):
                shutil.copy2(FIXTURES / name, workdir / name)
            commands = CheckpointInput(["n", *route])
            output = io.StringIO()
            runtime = BasicRuntime(stdin=commands, stdout=output)
            commands.runtime = runtime
            runtime.base_dir = workdir
            runtime.source_name = str(workdir / "advent.bas")
            runtime.clock_date = datetime.date(1978, 1, 3)
            runtime.clock_seconds = 16 * 60 * 60
            runtime.fixed_seed = 2
            runtime.rng.seed(2)
            runtime.load((workdir / "advent.bas").read_text(
                encoding="utf-8", errors="replace"
            ))
            try:
                try:
                    runtime.run(max_steps=250000)
                except CheckpointReached:
                    pass
                except Exception as error:
                    self.fail(f"Game failed: {error!r}\n{output.getvalue()}")
                else:
                    self.fail(f"Game ended before the next prompt\n{output.getvalue()}")
                text = output.getvalue()
                diagnostic = f"Prompt states: {commands.states!r}\nTranscript:\n{text}"
                self.assertEqual(len(commands.states), len(route) + 2, diagnostic)
                self.assertEqual(
                    [state["turns"] for state in commands.states[1:]],
                    list(range(len(route) + 1)),
                    diagnostic,
                )
                self.assertEqual(commands.states[-1]["source"], "advntr.bas", diagnostic)
                self.assertEqual(commands.states[-1]["location"], 94, diagnostic)
                self.assertEqual(runtime.eval("PROP%(DOOR%)"), 1, diagnostic)
                self.assertEqual(runtime.get("NUMDIE%"), 0, diagnostic)
                self.assertIn("The oil has freed up the hinges", text, diagnostic)
                self.assertNotIn("Sorry, no adventures now.", text, diagnostic)
            finally:
                runtime.close_all_files()


if __name__ == "__main__":
    unittest.main()
