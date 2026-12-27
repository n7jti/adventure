import tempfile
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime


class ExecutionBudgetExceeded(BaseException):
    pass


class PR3ReviewTest(unittest.TestCase):
    def run_bounded(self, runtime):
        original = runtime.execute
        count = 0

        def execute(*args):
            nonlocal count
            count += 1
            if count > 500:
                raise ExecutionBudgetExceeded()
            return original(*args)

        runtime.execute = execute
        try:
            try:
                runtime.run(max_steps=500)
            except ExecutionBudgetExceeded:
                self.fail("program exceeded the execution budget")
            self.assertTrue(runtime.stopped, runtime.debug_where())
        finally:
            runtime.execute = original

    def test_chain_target_dim_can_call_multiline_function(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "target.bas").write_text(
                "10 DIM #1%, A%(FNSIZE%())\n"
                "20 A%(3%)=7%:RESULT%=A%(3%):END\n"
                "100 DEF FNSIZE%()\n"
                "110 FNSIZE%=3%\n"
                "120 FNEND\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load('10 CHAIN "target"\n')
            self.run_bounded(runtime)
            self.assertEqual(runtime.get("RESULT%"), 7)
            self.assertEqual(runtime.array_dims["A%"], (4,))

    def test_queued_branch_abandoned_by_nonlocal_function_goto(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN GOSUB 100:A%=FNF%():BAD%=1% ELSE END\n"
            "20 BAD%=2%:END\n"
            "50 GOOD%=7%:END\n"
            "100 RETURN\n"
            "200 DEF FNF%()\n"
            "210 GOTO 50\n"
            "220 FNEND\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("GOOD%"), 7)
        self.assertEqual(runtime.get("BAD%"), 0)
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_resumed_branch_transfers_start_at_first_target_statement(self):
        for action, destination in (
                ("GOTO 40", "40 X%=7%:END\n"),
                ("GOSUB 40:Y%=8%", "40 X%=7%:RETURN\n")):
            with self.subTest(action=action):
                runtime = BasicRuntime()
                runtime.load(
                    "10 ON ERROR GOTO 100\n"
                    f"20 IF 1% THEN A%=1%/0%:{action} ELSE END\n"
                    "30 END\n"
                    + destination
                    + "100 C%=1%:RESUME NEXT\n"
                )
                self.run_bounded(runtime)
                self.assertEqual(runtime.get("X%"), 7)
                if action.startswith("GOSUB"):
                    self.assertEqual(runtime.get("Y%"), 8)

    def test_next_in_other_queued_branch_restores_original_loop(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN FOR I%=1% TO 3%:GOSUB 100:N%=N%+1%\n"
            "20 IF 1% THEN GOSUB 100:NEXT I% ELSE END\n"
            "30 END\n"
            "100 RETURN\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("N%"), 3)
        self.assertEqual(runtime.get("I%"), 4)
        self.assertEqual(runtime.for_stack, [])
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_record_copy_does_not_replace_different_destination_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed = BasicRuntime()
            seed.base_dir = root
            seed.load(
                '10 DIM #1%, A%(4%):OPEN "source.dat" FOR OUTPUT AS FILE 1%\n'
                "20 A%(2%)=11%:CLOSE 1%:END\n"
            )
            seed.run()
            copier = BasicRuntime()
            copier.base_dir = root
            copier.load(
                "10 DIM #1%, A%(4%):DIM #2%, B%(4%)\n"
                '20 OPEN "source.dat" FOR INPUT AS FILE 1%\n'
                '30 OPEN "destination.dat" FOR OUTPUT AS FILE 2%\n'
                "40 FIELD #1%,512% AS IN$:FIELD #2%,512% AS OUT$\n"
                "50 B%(2%)=37%:GET #1%,RECORD 1%:LSET OUT$=IN$\n"
                "60 PUT #2%,RECORD 1%:CLOSE 1%,2%:END\n"
            )
            try:
                copier.run()
            finally:
                copier.close_all_files()
            check = BasicRuntime()
            check.base_dir = root
            check.load(
                '10 DIM #2%, B%(4%):OPEN "destination.dat" FOR INPUT AS FILE 2%\n'
                "20 RESULT%=B%(2%):CLOSE 2%:END\n"
            )
            try:
                check.run()
            finally:
                check.close_all_files()
            self.assertEqual(check.get("RESULT%"), 37)

    def test_function_branch_error_resume_next_returns_to_caller(self):
        for caller in ("A%=FNF%():B%=7%",
                       "IF 1% THEN A%=FNF%():B%=7% ELSE B%=8%"):
            with self.subTest(caller=caller):
                runtime = BasicRuntime()
                runtime.load(
                    "10 ON ERROR GOTO 300\n"
                    f"20 {caller}\n"
                    "30 END\n"
                    "100 DEF FNF%()\n"
                    "110 IF 1% THEN X%=1%/0%:Y%=9% ELSE Y%=8%\n"
                    "120 FNEND\n"
                    "300 RESUME NEXT\n"
                )
                self.run_bounded(runtime)
                self.assertEqual(runtime.get("B%"), 7)
                self.assertEqual(runtime.get("Y%"), 0)

    def test_reset_discards_old_branch_continuation(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF C% THEN GOSUB 100:END ELSE X%=9%\n"
            "20 END\n"
            "100 RETURN\n"
        )
        runtime.set("C%", 1)
        self.run_bounded(runtime)
        runtime.set("C%", 0)
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("X%"), 9)

    def test_queued_branch_accepts_line_number_action(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN 30:GOSUB 100\n"
            "20 END\n"
            "30 X%=7%:END\n"
            "100 RETURN\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("X%"), 7)

    def test_nested_branch_error_resumes_at_failed_inner_statement(self):
        for resume, expected_a in (("RESUME", 1), ("RESUME NEXT", 0)):
            with self.subTest(resume=resume):
                runtime = BasicRuntime()
                runtime.load(
                    "10 ON ERROR GOTO 300\n"
                    "20 IF 1% THEN GOSUB 100:"
                    "IF 1% THEN X%=X%+1%:A%=1%/D%:B%=7% "
                    "ELSE B%=9% ELSE B%=8%\n"
                    "30 C%=B%:END\n"
                    "100 RETURN\n"
                    f"300 D%=1%:{resume}\n"
                )
                self.run_bounded(runtime)
                self.assertEqual(runtime.get("X%"), 1)
                self.assertEqual(runtime.get("A%"), expected_a)
                self.assertEqual(runtime.get("B%"), 7)
                self.assertEqual(runtime.get("C%"), 7)

    def test_explicit_resume_discards_nested_error_continuations(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 300\n"
            "20 IF 1% THEN GOSUB 100:"
            "IF 1% THEN A%=1%/0%:B%=2% ELSE B%=3% ELSE B%=4%\n"
            "30 BAD%=1%:END\n"
            "100 RETURN\n"
            "300 RESUME 400\n"
            "400 GOOD%=1%:END\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("BAD%"), 0)
        self.assertEqual(runtime.get("B%"), 0)
        self.assertEqual(runtime.get("GOOD%"), 1)

    def test_false_nested_if_ends_queued_branch_without_skipping_next_line(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN GOSUB 100:IF 0% THEN A%=1%:B%=2%\n"
            "20 C%=3%:D%=4%:END\n"
            "100 RETURN\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("A%"), 0)
        self.assertEqual(runtime.get("B%"), 0)
        self.assertEqual(runtime.get("C%"), 3)
        self.assertEqual(runtime.get("D%"), 4)

    def test_queued_branch_for_next_retains_loop_position(self):
        for next_line in (False, True):
            with self.subTest(next_line=next_line):
                runtime = BasicRuntime()
                runtime.load(
                    "10 IF 1% THEN FOR I%=1% TO 3%:GOSUB 100:N%=N%+1%"
                    + ("\n20 NEXT I%\n30 END\n" if next_line
                       else ":NEXT I%\n20 END\n")
                    + "100 RETURN\n"
                )
                self.run_bounded(runtime)
                self.assertEqual(runtime.get("N%"), 3)
                self.assertEqual(runtime.get("I%"), 4)
                self.assertEqual(runtime.for_stack, [])

    def test_new_plain_error_does_not_resume_abandoned_branch(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 100\n"
            "20 IF 1% THEN A%=1%/0%:B%=7% ELSE B%=9%\n"
            "30 END\n"
            "100 H%=H%+1%:IF H%=1% THEN GOTO 200\n"
            "110 C%=1%:RESUME\n"
            "200 P%=P%+1%:Q%=1%/C%:R%=7%:END\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("H%"), 2)
        self.assertEqual(runtime.get("P%"), 1)
        self.assertEqual(runtime.get("Q%"), 1)
        self.assertEqual(runtime.get("R%"), 7)
        self.assertEqual(runtime.get("B%"), 0)

    def test_new_queued_error_discards_abandoned_error_branch(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 100\n"
            "20 IF 1% THEN A%=1%/0%:B%=7% ELSE B%=9%\n"
            "30 END\n"
            "100 H%=H%+1%:IF H%=1% THEN GOTO 200\n"
            "110 C%=1%:RESUME NEXT\n"
            "200 IF 1% THEN GOSUB 250:Q%=1%/C%:R%=7%\n"
            "210 END\n"
            "250 RETURN\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("H%"), 2)
        self.assertEqual(runtime.get("R%"), 7)
        self.assertEqual(runtime.get("B%"), 0)
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_handler_branch_resume_targets_original_error_branch(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 100\n"
            "20 IF 1% THEN A%=1%/0%:B%=7% ELSE B%=9%\n"
            "30 C%=B%:END\n"
            "100 IF 1% THEN GOSUB 200:RESUME NEXT\n"
            "200 RETURN\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("B%"), 7)
        self.assertEqual(runtime.get("C%"), 7)
        self.assertEqual(runtime.branch_resume_stack, [])

    def test_nested_if_after_statement_keeps_both_else_groups(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN A%=1%:IF 0% THEN B%=2%:C%=2% "
            "ELSE B%=3%:C%=3% ELSE A%=4%\n"
            "20 END\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("A%"), 1)
        self.assertEqual(runtime.get("B%"), 3)
        self.assertEqual(runtime.get("C%"), 3)

    def test_return_discards_subroutine_branch_before_resuming_caller(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 GOSUB 100:X%=7%:END\n"
            "100 IF 1% THEN GOSUB 200:RETURN\n"
            "110 BAD%=1%:END\n"
            "200 RETURN\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("X%"), 7)
        self.assertEqual(runtime.get("BAD%"), 0)

    def test_nested_branch_return_clears_stale_source_cursors(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF 1% THEN GOSUB 100:IF 1% THEN GOSUB 200:"
            "A%=1%:GOSUB 300:B%=2%\n"
            "20 C%=B%:END\n"
            "100 RETURN\n"
            "200 RETURN\n"
            "300 Q%=6%:RETURN\n"
        )
        self.run_bounded(runtime)
        self.assertEqual(runtime.get("A%"), 1)
        self.assertEqual(runtime.get("Q%"), 6)
        self.assertEqual(runtime.get("B%"), 2)
        self.assertEqual(runtime.get("C%"), 2)


if __name__ == "__main__":
    unittest.main()
