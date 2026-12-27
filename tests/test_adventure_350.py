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


class Adventure350Test(unittest.TestCase):
    def test_350_point_walkthrough(self):
        with tempfile.TemporaryDirectory() as directory:
            workdir = Path(directory)
            for name in ("advent.bas", "advntr.bas", "advent.txt"):
                shutil.copy2(FIXTURES / name, workdir / name)
            commands = (FIXTURES / "walkthrough_350.txt").read_text(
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


if __name__ == "__main__":
    unittest.main()
