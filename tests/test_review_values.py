import io
import unittest

from interpreter.basic import BasicRuntime


class ReviewValuesTest(unittest.TestCase):
    def test_uninitialized_scalars_do_not_match_variable_prefixes(self):
        runtime = BasicRuntime()
        runtime.set("ANSWER", 42)
        self.assertEqual(runtime.eval("A"), 0)
        runtime.set("AB$", "text")
        self.assertEqual(runtime.eval("A$"), "")
        self.assertEqual(runtime.eval("ANSWER"), 42)

    def test_single_line_integer_function_converts_result(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 DEF FNF%=5/2\n"
            "20 DEF FNG%=-5/2\n"
            "30 A=FNF%:B=FNG%\n"
            "40 END\n"
        )
        runtime.run()
        self.assertEqual(runtime.get("A"), 2)
        self.assertEqual(runtime.get("B"), -2)

    def test_str_preserves_significant_fractional_digits(self):
        runtime = BasicRuntime()
        self.assertEqual(runtime.eval("STR$(10.05)"), "10.05")
        self.assertEqual(runtime.eval("STR$(100.01)"), "100.01")
        self.assertEqual(runtime.eval("STR$(10.0)"), "10")

    def test_num1_formats_without_sign_padding(self):
        runtime = BasicRuntime()
        self.assertEqual(runtime.eval("NUM1$(90%)"), "90")
        self.assertEqual(runtime.eval("NUM1$(0%)"), "0")
        self.assertEqual(runtime.eval("NUM1$(-2.5)"), "-2.5")

    def test_one_dimensional_array_rejects_out_of_range_indexes(self):
        runtime = BasicRuntime()
        runtime.load("10 DIM A%(2%)\n20 END\n")
        runtime.run()
        runtime.assign_input_value("A%(0%)", 7)
        runtime.assign_input_value("A%(2%)", 9)
        for expression in ("A%(-1%)", "A%(3%)"):
            with self.subTest(expression=expression):
                with self.assertRaises(IndexError):
                    runtime.eval(expression)
        for target in ("A%(-1%)", "A%(3%)"):
            with self.subTest(target=target):
                with self.assertRaises(IndexError):
                    runtime.assign_input_value(target, 1)
        self.assertEqual(runtime.eval("A%(0%)"), 7)
        self.assertEqual(runtime.eval("A%(2%)"), 9)

    def test_print_using_integer_field_formats_float_value(self):
        output = io.StringIO()
        runtime = BasicRuntime(stdout=output)
        runtime.load(
            '10 PRINT USING "##",5\n'
            '20 PRINT USING "##",5.7\n'
            "30 END\n"
        )
        runtime.run()
        self.assertEqual(output.getvalue(), " 5\n 6\n")

    def test_array_assignments_convert_to_declared_type(self):
        runtime = BasicRuntime()
        runtime.load(
            "10 DIM A%(2%), B$(2%)\n"
            '20 A%(1%)=-3.8:B$(1%)=123\n'
            "30 END\n"
        )
        runtime.run()
        self.assertEqual(runtime.arrays["A%"][(1,)], -3)
        self.assertEqual(runtime.eval("B$(1%)"), "123.0")


if __name__ == "__main__":
    unittest.main()
