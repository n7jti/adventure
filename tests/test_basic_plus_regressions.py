import io
import datetime
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from interpreter import basic
from interpreter.basic import BasicRuntime


class BasicPlusRegressionTest(unittest.TestCase):
    def test_integer_and_floating_division(self):
        runtime = BasicRuntime()
        runtime.set("N%", 5)
        self.assertEqual(runtime.eval("N%/2%"), 2)
        self.assertEqual(runtime.eval("N%/2"), 2.5)
        self.assertEqual(runtime.eval("5/2"), 2.5)
        self.assertEqual(runtime.eval("(N%+1%)/4%"), 1)

    def test_nested_else_binds_to_nearest_if(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 IF A% THEN IF B% THEN X%=1% ELSE X%=2%\n"
            "20 END\n"
        )
        runtime.run()
        self.assertEqual(runtime.get("X%"), 0)
        runtime.set("A%", 1)
        runtime.run()
        self.assertEqual(runtime.get("X%"), 2)
        runtime.set("B%", 1)
        runtime.run()
        self.assertEqual(runtime.get("X%"), 1)

    def test_function_body_on_def_line_runs_once(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 X%=FNF%()\n"
            "20 END\n"
            "100 DEF FNF%() \\ A%=A%+1% \\ FNF%=A%\n"
            "110 FNEND\n"
        )
        runtime.run()
        self.assertEqual(runtime.get("X%"), 1)

    def test_bare_single_line_function_call(self):
        runtime = BasicRuntime()
        runtime.load("10 DEF FNF%=7%\n20 A%=FNF%\n30 END\n")
        runtime.run()
        self.assertEqual(runtime.get("A%"), 7)

    def test_multidimensional_array_upper_bounds(self):
        runtime = BasicRuntime()
        runtime.load("10 DIM A%(1%,1%)\n20 END\n")
        runtime.run()
        with self.assertRaises(IndexError):
            runtime.eval("A%(99%,0%)")
        with self.assertRaises(IndexError):
            runtime.assign_input_value("A%(0%,99%)", 1)

    def test_backslashes_inside_strings_are_preserved(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load('10 PRINT "A\\B"\n20 END\n')
        runtime.run()
        self.assertEqual(output.getvalue(), "A\\B\n")

    def test_single_quoted_strings_preserve_syntax_characters(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load(
            """10 A$='IF, ELSE: "YES" \\ & (OK)' : PRINT A$
20 IF 'THEN'='THEN' THEN PRINT 'FOR; UNTIL, ELSE' ELSE PRINT 'wrong'
25 PRINT "DON'T" : REM don't print: PRINT "wrong"
30 DATA 'A,B', 'C:D'
40 READ B$, C$
50 PRINT B$;C$
60 ' comment: PRINT "not printed"
70 END
"""
        )
        runtime.run()
        self.assertEqual(
            output.getvalue(),
            'IF, ELSE: "YES" \\ & (OK)\nFOR; UNTIL, ELSE\nDON\'T\nA,BC:D\n',
        )

    def test_unterminated_single_quoted_string_is_rejected(self):
        with self.assertRaises(SyntaxError):
            BasicRuntime().load("10 PRINT 'unterminated\n20 END\n")

    def test_single_quoted_prompt_and_apostrophe_in_input(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdin=io.StringIO("don't\n"), stdout=output)
        runtime.load("10 INPUT 'Answer'; A$\n20 PRINT A$\n30 END\n")
        runtime.run()
        self.assertEqual(output.getvalue(), "Answer? don't\n")

    def test_conditional_comments_do_not_scan_apostrophes(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load(
            "10 IF 1% THEN REM don't print anything\n"
            "20 IF 1% THEN ' don't print anything\n"
            "30 IF 0% THEN PRINT 'wrong' ELSE REM don't print anything\n"
            "40 IF 0% THEN PRINT 'wrong' ELSE ' don't print anything\n"
            '50 PRINT "continued"\n'
            "60 END\n"
        )
        runtime.run()
        self.assertEqual(output.getvalue(), "continued\n")

    def test_error_inside_function_retains_type_and_basic_location(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = BasicRuntime()
            runtime.base_dir = Path(directory)
            runtime.load(
                "10 ON ERROR GOTO 50\n"
                "20 X%=FNF%()\n"
                "30 END\n"
                "50 E%=ERR:L%=ERL:END\n"
                "100 DEF FNF%()\n"
                '110 OPEN "missing.dat" FOR INPUT AS FILE 1%\n'
                "120 FNEND\n"
            )
            runtime.run()
            self.assertEqual(runtime.get("E%"), 5)
            self.assertEqual(runtime.get("L%"), 110)

    def test_print_function_error_retains_type_and_basic_location(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = BasicRuntime()
            runtime.base_dir = Path(directory)
            runtime.load(
                "10 ON ERROR GOTO 50\n"
                "20 PRINT FNF%()\n"
                "30 END\n"
                "50 E%=ERR:L%=ERL:END\n"
                "100 DEF FNF%()\n"
                '110 OPEN "missing.dat" FOR INPUT AS FILE 1%\n'
                "120 FNEND\n"
            )
            runtime.run()
            self.assertEqual(runtime.get("E%"), 5)
            self.assertEqual(runtime.get("L%"), 110)

    def test_function_argument_conversion_failure_restores_caller_values(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 50\n"
            "20 X%=7%:Y%=8%\n"
            '30 A%=FNF%(42%,"bad")\n'
            "40 END\n"
            "50 RESULT%=X%:END\n"
            "100 DEF FNF%(X%,Y%)=X%+Y%\n"
        )
        runtime.run()
        self.assertEqual(runtime.get("RESULT%"), 7)

    def test_multiline_function_argument_conversion_failure_restores_caller_values(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 ON ERROR GOTO 50\n"
            "20 X%=7%:Y%=8%\n"
            '30 A%=FNF%(42%,"bad")\n'
            "40 END\n"
            "50 RESULT%=X%:END\n"
            "100 DEF FNF%(X%,Y%)\n"
            "110 FNF%=X%+Y%\n"
            "120 FNEND\n"
        )
        runtime.run()
        self.assertEqual(runtime.get("RESULT%"), 7)

    def test_interactive_input_preserves_empty_fields(self):
        responses = iter(["a,,c"])
        runtime = BasicRuntime(input_func=lambda prompt: next(responses))
        runtime.load("10 INPUT A$,B$,C$\n20 END\n")
        runtime.run()
        self.assertEqual(
            [runtime.get(name) for name in ("A$", "B$", "C$")],
            ["a", "", "c"],
        )

    def test_rem_after_statement_separator_consumes_rest_of_line(self):
        runtime = BasicRuntime()
        runtime.load("10 A%=1%:REM ignore: A%=2%\n20 END\n")
        runtime.run()
        self.assertEqual(runtime.get("A%"), 1)

    def test_record_output_persists_without_mapped_arrays(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = BasicRuntime()
            runtime.base_dir = Path(directory)
            runtime.load(
                '10 OPEN "records.dat" FOR OUTPUT AS FILE 1%\n'
                "20 FIELD #1%,4% AS VALUE$\n"
                '30 VALUE$="OK"\n'
                "40 PUT #1%, RECORD 1%\n"
                "50 CLOSE 1%:END\n"
            )
            runtime.run()
            self.assertEqual((Path(directory) / "records.dat").read_bytes(),
                             b"OK  ")

    def test_close_prefixed_variables_are_assignments(self):
        runtime = BasicRuntime()
        runtime.load(
            '10 CLOSED%=-1%:CLOSE%=7%:CLOSED$="yes"\n'
            "20 END\n"
        )
        runtime.run()
        self.assertEqual(runtime.get("CLOSED%"), -1)
        self.assertEqual(runtime.get("CLOSE%"), 7)
        self.assertEqual(runtime.get("CLOSED$"), "yes")

    def test_modifier_keywords_inside_strings_are_ignored(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load(
            '10 PRINT "READY IF NEEDED FOR TOMORROW UNTIL THEN"\n'
            "20 END\n"
        )
        runtime.run()
        self.assertEqual(
            output.getvalue(), "READY IF NEEDED FOR TOMORROW UNTIL THEN\n")

    def test_conditional_modifiers_preserve_quoted_assignment(self):
        for outer, inner, expected in ((0, 1, ""), (1, 0, ""), (1, 1, "POUR IF READY")):
            with self.subTest(outer=outer, inner=inner):
                runtime = BasicRuntime()
                runtime.load(
                    '10 IF A% THEN B$="POUR IF READY" IF C%\n'
                    '20 D$="KEEP FOR NOW" UNLESS C%\n'
                    "30 END\n"
                )
                runtime.set("A%", outer)
                runtime.set("C%", inner)
                runtime.run()
                self.assertEqual(runtime.get("B$"), expected)
                self.assertEqual(runtime.get("D$"), "" if inner else "KEEP FOR NOW")

    def test_loop_modifiers_preserve_quoted_output(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load(
            '10 PRINT "ONE FOR ALL" FOR I%=1% TO 2%\n'
            '20 PRINT "DONE UNTIL NOW" UNTIL 1%\n'
            "30 END\n"
        )
        runtime.run()
        self.assertEqual(output.getvalue(), "ONE FOR ALL\nONE FOR ALL\nDONE UNTIL NOW\n")

    def test_until_modifier_checks_after_each_execution(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 A%=A%+1% UNTIL A%>=0%\n"
            "20 B%=B%+1% UNTIL B%=3%\n"
            "30 END\n"
        )
        runtime.run()
        self.assertEqual(runtime.get("A%"), 1)
        self.assertEqual(runtime.get("B%"), 3)

    def test_input_line_preserves_record_terminator(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.txt"
            path.write_bytes(b"first line\r\n")
            output = io.StringIO()
            runtime = BasicRuntime(stdout=output)
            runtime.base_dir = Path(directory)
            runtime.load(
                '10 OPEN "input.txt" FOR INPUT AS FILE 1%\n'
                "20 INPUT LINE #1%, VALUE$\n"
                "30 END\n"
            )
            try:
                runtime.run()
                self.assertEqual(runtime.get("VALUE$"), "first line\r\n")
            finally:
                runtime.close_all_files()

    def test_print_semicolon_before_for_remains_continuous(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load(
            '10 PRINT "ONE"; FOR I%=1% TO 2%\n'
            "20 END\n"
        )
        runtime.run()
        self.assertEqual(output.getvalue(), "ONEONE")

    def test_modifier_loops_stop_after_control_transfers(self):
        cases = (
            ("10 GOTO 50 FOR I%=1% TO 5%\n50 END\n", ("I%",)),
            ("10 GOTO 50 FOR I%=1% TO 5% FOR J%=1% TO 5%\n50 END\n",
             ("I%", "J%")),
            ("10 GOTO 50 UNTIL 1%\n50 END\n", ()),
        )
        for source, variables in cases:
            runtime = BasicRuntime()
            runtime.load(source)
            runtime.run()
            self.assertEqual(runtime.jump_generation, 1)
            for name in variables:
                self.assertEqual(runtime.get(name), 1)

    def test_kill_evaluates_filename_expression_and_removes_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = BasicRuntime()
            runtime.base_dir = Path(directory)
            runtime.set("LDN$", "")
            data = Path(directory) / "ADVENT.DAT"
            data.write_text("data", encoding="utf-8")
            Path(str(data) + ".json").write_text("{}", encoding="utf-8")
            runtime.execute('KILL LDN$+"ADVENT.DAT"', 0, 0)
            self.assertFalse(data.exists())
            self.assertFalse(Path(str(data) + ".json").exists())

    def test_mat_read_consumes_only_declared_elements(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 DIM A(2):DATA 1,2,3\n"
            "20 MAT READ A:READ B:END\n"
        )
        runtime.run()
        self.assertEqual(runtime.eval("A(1%)"), 1)
        self.assertEqual(runtime.eval("A(2%)"), 2)
        self.assertEqual(runtime.get("B"), 3)
        self.assertEqual(runtime.data_pos, 3)

    def test_if_else_branches_survive_statement_separators(self):
        for condition, expected_a, expected_b in ((0, 3, 0), (1, 1, 2)):
            runtime = BasicRuntime()
            runtime.load(
                "10 IF C% THEN A%=1%:B%=2% ELSE A%=3%\n"
                "20 END\n"
            )
            runtime.set("C%", condition)
            runtime.run()
            self.assertEqual(runtime.get("A%"), expected_a)
            self.assertEqual(runtime.get("B%"), expected_b)

    def test_runtime_def_accepts_suffix_and_skips_function_body(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 DEF FNF%(X%)=X%+1%\n"
            "20 A%=FNF%(2%)\n"
            "30 DEF FNG%()\n"
            "40 COUNT%=COUNT%+1%\n"
            "50 FNG%=COUNT%\n"
            "60 FNEND\n"
            "70 B%=FNG%()\n"
            "80 END\n"
        )
        runtime.run()
        self.assertEqual(runtime.get("A%"), 3)
        self.assertEqual(runtime.get("B%"), 1)
        self.assertEqual(runtime.get("COUNT%"), 1)

    def test_print_using_matches_string_and_numeric_fields(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load(
            '10 PRINT USING "DAY: \\        \\ ##:00 TO ##:00",'
            'DAY$,FROM%,TILL%\n'
            "20 END\n"
        )
        runtime.set("DAY$", "MONDAY")
        runtime.set("FROM%", 1)
        runtime.set("TILL%", 4)
        runtime.run()
        self.assertEqual(output.getvalue(), "DAY: MONDAY      1:00 TO  4:00\n")

    def test_print_using_string_field_includes_delimiters_in_width(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load(
            '10 PRINT USING "\\        \\|", "MON - FRI:"\n'
            '20 PRINT USING "\\  \\|", "A"\n'
            '30 PRINT USING "\\  \\|", "12345"\n'
            "40 END\n"
        )
        runtime.run()
        self.assertEqual(output.getvalue(), "MON - FRI:|\nA   |\n1234|\n")

    def test_pickle_sidecar_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = BasicRuntime()
            runtime.base_dir = Path(directory)
            marker = Path(directory) / "executed"
            data = Path(directory) / "input.dat"
            data.write_text("", encoding="utf-8")
            payload = "cos\nsystem\n(S'touch %s'\ntR." % marker
            Path(str(data) + ".pkl").write_text(payload, encoding="utf-8")
            runtime.open_file(1, "input.dat", "r")
            runtime.close_file(1)
            self.assertFalse(marker.exists())

    def test_mat_input_records_item_count(self):
        runtime = BasicRuntime(stdin=io.StringIO("3,4,5,6\n"), stdout=io.StringIO())
        runtime.load(
            '10 DIM A(10):OPEN "KB:" FOR INPUT AS FILE 2%\n'
            "20 MAT INPUT #2%, A\n"
            "30 END\n"
        )
        try:
            runtime.run()
            self.assertEqual(runtime.get("NUM"), 4)
            self.assertEqual(runtime.eval("A(4%)"), 6)
        finally:
            runtime.close_all_files()

    def test_mapped_array_changes_survive_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = BasicRuntime()
            runtime.base_dir = Path(directory)
            runtime.load(
                '10 DIM #1%, A%(4%)\n'
                '20 OPEN "test.dat" FOR OUTPUT AS FILE 1%\n'
                "30 A%(2%)=37%\n"
                "40 CLOSE 1%\n"
                '50 OPEN "test.dat" FOR INPUT AS FILE 1%\n'
                "60 X%=A%(2%):A%(2%)=42%:CLOSE 1%\n"
                '70 OPEN "test.dat" FOR INPUT AS FILE 1%\n'
                "80 Y%=A%(2%):END\n"
            )
            try:
                runtime.run()
                self.assertEqual(runtime.get("X%"), 37)
                self.assertEqual(runtime.get("Y%"), 42)
            finally:
                runtime.close_all_files()

    def test_cvt_removes_padding_and_normalizes_input(self):
        runtime = BasicRuntime()
        self.assertEqual(runtime.eval('CVT$$("ROD ",-1%)'), "ROD")
        self.assertEqual(runtime.eval('CVT$$("  get   lamp  ",252%)'), "GET LAMP")

    def test_right_preserves_both_dialect_conventions(self):
        runtime = BasicRuntime()
        self.assertEqual(runtime.eval('RIGHT$("ABCDE",2)'), "DE")
        self.assertEqual(runtime.eval('RIGHT$("ABCDE",0)'), "")
        self.assertEqual(runtime.eval('RIGHT("ABCDE",2%)'), "BCDE")

    def test_fixed_seed_survives_randomize_and_date_is_overridable(self):
        runtime = BasicRuntime()
        runtime.fixed_seed = 12
        runtime.rng.seed(12)
        runtime.clock_date = datetime.date(1978, 1, 3)
        runtime.load("10 A=RND:RANDOMIZE:B=RND\n20 END\n")
        runtime.run()
        expected = random.Random(12)
        self.assertEqual(runtime.get("A"), expected.random())
        self.assertEqual(runtime.get("B"), expected.random())
        self.assertEqual(runtime.eval("DATE$(0%)"), "03-Jan-78")

    def test_cli_closes_channels_on_unhandled_error(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "error.bas"
            source.write_text(
                '10 OPEN "test.dat" FOR OUTPUT AS FILE 1%\n'
                "20 A=UNKNOWN(1)\n", encoding="utf-8"
            )
            runtime = BasicRuntime(stdout=io.StringIO())
            with mock.patch.object(basic, "BasicRuntime", return_value=runtime), \
                    mock.patch.object(basic.sys, "stderr", io.StringIO()):
                self.assertEqual(basic.main([str(source)]), 1)
            self.assertFalse(runtime.files)


if __name__ == "__main__":
    unittest.main()
