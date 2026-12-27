import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "adventure_pdp11"
PATCHED_FIXTURES = ROOT / "adventure_pdp11_patched"
WALKTHROUGH = ROOT / "walkthrough" / "walkthrough_350.txt"


class Adventure350Test(unittest.TestCase):
    def run_walkthrough(self, fixtures):
        with tempfile.TemporaryDirectory() as directory:
            workdir = Path(directory)
            for name in ("advent.bas", "advntr.bas", "advent.txt"):
                shutil.copy2(fixtures / name, workdir / name)
            commands = WALKTHROUGH.read_text(
                encoding="utf-8"
            )
            commands = "n\n" + commands
            environment = os.environ.copy()
            environment["PYTHONPATH"] = str(ROOT)
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "interpreter.basic",
                    str(workdir / "advent.bas"),
                    "--seed",
                    "15",
                    "--time",
                    "16:00",
                    "--date",
                    "1978-01-03",
                ],
                input=commands,
                text=True,
                capture_output=True,
                cwd=workdir,
                env=environment,
                timeout=180,
            )
            output = result.stdout + result.stderr
            diagnostic = output[-12000:]
            self.assertEqual(result.returncode, 0, diagnostic)
            scores = list(re.finditer(
                r"You scored\s+(\d+)\s+out of a possible\s+(\d+)\b",
                output,
                re.IGNORECASE,
            ))
            self.assertEqual(len(scores), 1, diagnostic)
            self.assertEqual(scores[0].groups(), ("350", "350"), diagnostic)
            self.assertRegex(
                output[scores[0].end():],
                re.compile(r"adventurer grandmaster", re.IGNORECASE),
            )
            for failure in ("Please answer the question.", "I see no ",
                            "You can't carry anything more.",
                            "Sorry, no adventures now.", "Fatal error"):
                self.assertNotIn(failure, output, diagnostic)
            return result.stdout

    def test_original_350_point_walkthrough(self):
        self.run_walkthrough(FIXTURES)

    def test_patched_350_point_walkthrough(self):
        output = self.run_walkthrough(PATCHED_FIXTURES)
        transcript = (ROOT / "walkthrough" / "walkthrough_350_transcript.txt").read_text(
            encoding="utf-8"
        ).split("\n\n", 1)[1]
        inputs = re.findall(r"\n\[Player: ([^\n]*)\]\n", transcript)
        self.assertEqual(inputs, ["n", *WALKTHROUGH.read_text(encoding="utf-8").splitlines()])
        self.assertEqual(re.sub(r"\n\[Player: [^\n]*\]\n", "", transcript), output)


if __name__ == "__main__":
    unittest.main()
