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
    @unittest.skipUnless(
        os.environ.get("ADVENTURE_RUN_350") == "1",
        "350-point walkthrough is unfinished; set ADVENTURE_RUN_350=1 to run",
    )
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
                    "1",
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
            self.assertEqual(result.returncode, 0, output[-4000:])
            self.assertRegex(output, r"350\s+out of\s+(?:a possible\s+)?350|350/350")
            self.assertRegex(
                output,
                re.compile(
                    r"(grandmaster|congratulations|adventure is over|well done)",
                    re.IGNORECASE,
                ),
            )


if __name__ == "__main__":
    unittest.main()
