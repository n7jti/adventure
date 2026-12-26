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
