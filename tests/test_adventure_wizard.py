import datetime
import io
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime


FIXTURES = Path(__file__).resolve().parents[1] / "adventure_pdp11_patched"


class EchoInput(io.StringIO):
    def __init__(self, commands, output):
        super().__init__("\n".join(commands) + "\n")
        self.output = output

    def readline(self, *args):
        line = super().readline(*args)
        if line:
            self.output.write(line)
        return line


class AdventureWizardTest(unittest.TestCase):
    def run_game(self, commands, hour=10, restart=False, setup_commands=()):
        with tempfile.TemporaryDirectory() as directory:
            workdir = Path(directory)
            for name in ("advent.bas", "advntr.bas", "advent.txt"):
                shutil.copy2(FIXTURES / name, workdir / name)
            sessions = (
                ([["n", "n"]] if restart else [])
                + list(setup_commands) + [commands]
            )
            for inputs in sessions:
                output = io.StringIO()
                runtime = BasicRuntime(stdin=EchoInput(inputs, output), stdout=output)
                runtime.base_dir = workdir
                runtime.source_name = str(workdir / "advent.bas")
                runtime.clock_date = datetime.date(1978, 1, 3)
                runtime.clock_seconds = hour * 60 * 60
                runtime.fixed_seed = 1
                runtime.rng.seed(1)
                runtime.load((workdir / "advent.bas").read_text(
                    encoding="utf-8", errors="replace"
                ))
                try:
                    try:
                        runtime.run(max_steps=250000)
                    except EOFError:
                        pass
                finally:
                    runtime.close_all_files()
            return output.getvalue()

    def test_off_hours_prompts_and_hours_are_readable(self):
        output = self.run_game(["yes", "WRONG", "n"])
        self.assertIn("MON - FRI:", output)
        self.assertIn("15:00 TO 24:00\n", output)
        self.assertIn("Are you a wizard? yes\n", output)
        self.assertIn("Say the magic word!\nWRONG\n", output)
        self.assertIn("Would you like to do that? n\n", output)

    def test_default_wizard_challenge_accepts_computed_response(self):
        output = self.run_game(["yes", "DWARF", "CV@QE", "n"])
        self.assertIn("Do you know what I thought it was? CV@QE\n", output)
        self.assertIn("Oh dear, you really ARE a wizard!", output)
        self.assertNotIn("you are nothing but a charlatan", output)

    def test_default_wizard_challenge_rejects_number_as_response(self):
        output = self.run_game(["yes", "DWARF", "11111", "n"])
        self.assertIn("Do you know what I thought it was? 11111\n", output)
        self.assertIn("you are nothing but a charlatan", output)

    def test_reloaded_database_preserves_prompt_spacing(self):
        output = self.run_game(["yes", "DWARF", "11111", "n"], restart=True)
        self.assertIn("Are you a wizard? yes\n", output)
        self.assertIn("Do you know what I thought it was? 11111\n", output)
        self.assertIn("Would you like to do that? n\n", output)

    def test_magic_mode_reaches_maintenance_after_wizard_challenge(self):
        output = self.run_game(
            ["n", "MAGIC MODE", "yes", "DWARF", "CV@QE", "n", "n"], hour=16
        )
        self.assertIn("Oh dear, you really ARE a wizard!", output)
        self.assertIn("Do you wish to see the hours?", output)
        self.assertIn("Do you wish to change the hours?", output)

    def test_restart_latency_is_persisted_and_blank_keeps_previous_value(self):
        prefix = ["n", "MAGIC MODE", "yes", "DWARF", "CV@QE",
                  "n", "n", "n", "", "", ""]
        for value, expected in (("0", 0), ("12", 45), ("60", 60), ("-1", 90)):
            with self.subTest(value=value):
                output = self.run_game(
                    prefix, hour=16,
                    setup_commands=[prefix + [value, "n"]],
                )
                self.assertIn(
                    f"Latency for restart (null to leave at {expected})?", output
                )
        output = self.run_game(
            prefix, hour=16,
            setup_commands=[prefix + ["0", "n"], prefix + ["", "n"]],
        )
        self.assertIn("Latency for restart (null to leave at 0)?", output)

    def test_zero_latency_allows_immediate_resume(self):
        setup = [
            "n", "MAGIC MODE", "yes", "DWARF", "CV@QE",
            "n", "n", "n", "", "", "", "0", "n",
            "n", "SUSPEND", "yes",
        ]
        output = self.run_game(["LOOK"], hour=16, setup_commands=[setup])
        self.assertIn("You're at end of road again.", output)
        self.assertIn("LOOK\n", output)
        self.assertNotIn("This adventure was suspended a mere", output)

    def test_hours_include_midnight_in_both_patched_modules(self):
        for module in ("advent.bas", "advntr.bas"):
            for mask, intervals in (
                (2 ** 24 - 2, ["0:00 TO  1:00"]),
                (2 ** 8, ["0:00 TO  8:00", "9:00 TO 24:00"]),
            ):
                with self.subTest(module=module, mask=mask):
                    output = io.StringIO()
                    runtime = BasicRuntime(stdout=output)
                    runtime.load((FIXTURES / module).read_text(
                        encoding="utf-8", errors="replace"
                    ))
                    runtime.eval(f'FNHOURSX%({mask},"TEST")')
                    self.assertEqual(
                        re.findall(r"\d+:00 TO\s+\d+:00", output.getvalue()),
                        intervals,
                    )

    def test_hours_other_boundaries_in_both_patched_modules(self):
        cases = (
            (2 ** 23 - 1, ["23:00 TO 24:00"]),
            (1, ["1:00 TO 24:00"]),
        )
        for module in ("advent.bas", "advntr.bas"):
            for mask, intervals in cases:
                with self.subTest(module=module, mask=mask):
                    output = io.StringIO()
                    runtime = BasicRuntime(stdout=output)
                    runtime.load((FIXTURES / module).read_text(
                        encoding="utf-8", errors="replace"
                    ))
                    runtime.eval(f'FNHOURSX%({mask},"TEST")')
                    self.assertEqual(
                        re.findall(r"\d+:00 TO\s+\d+:00", output.getvalue()),
                        intervals,
                    )
            for mask, message in ((0, "Open all day"), (2 ** 24 - 1, "Closed all day")):
                with self.subTest(module=module, mask=mask):
                    output = io.StringIO()
                    runtime = BasicRuntime(stdout=output)
                    runtime.load((FIXTURES / module).read_text(
                        encoding="utf-8", errors="replace"
                    ))
                    runtime.eval(f'FNHOURSX%({mask},"TEST")')
                    self.assertIn(message, output.getvalue())


if __name__ == "__main__":
    unittest.main()
