import tempfile
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime


class ReviewFileIOTest(unittest.TestCase):
    def test_mapped_array_output_keeps_snapshot_without_empty_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    '10 DIM #1%, A%(2%):OPEN "mapped.dat" FOR OUTPUT AS FILE 1%\n'
                    "20 A%(1%)=37%:CLOSE 1%:END\n"
                )
                runtime.run()
            finally:
                runtime.close_all_files()
            self.assertFalse((root / "mapped.dat").exists())
            self.assertTrue((root / "mapped.dat.json").exists())

    def test_mapped_snapshot_reopens_without_creating_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            writer = BasicRuntime()
            writer.base_dir = root
            try:
                writer.load(
                    '10 DIM #1%, A%(2%):OPEN "mapped.dat" FOR OUTPUT AS FILE 1%\n'
                    "20 A%(1%)=37%:CLOSE 1%:END\n"
                )
                writer.run()
            finally:
                writer.close_all_files()

            reader = BasicRuntime()
            reader.base_dir = root
            try:
                reader.load(
                    '10 DIM #1%, A%(2%):OPEN "mapped.dat" FOR INPUT AS FILE 1%\n'
                    "20 RESULT%=A%(1%):CLOSE 1%:END\n"
                )
                reader.run()
            finally:
                reader.close_all_files()
            self.assertEqual(reader.get("RESULT%"), 37)
            self.assertFalse((root / "mapped.dat").exists())

    def test_mapped_record_output_keeps_payload_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    '10 DIM #1%, A%(2%):OPEN "mapped.dat" FOR OUTPUT AS FILE 1%\n'
                    "20 FIELD #1%,4% AS VALUE$\n"
                    '30 VALUE$="data":PUT #1%,RECORD 1%:CLOSE 1%:END\n'
                )
                runtime.run()
            finally:
                runtime.close_all_files()
            self.assertEqual((root / "mapped.dat").read_bytes(), b"data")
            self.assertTrue((root / "mapped.dat.json").exists())

    def test_empty_sequential_output_still_creates_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load('10 OPEN "empty.dat" FOR OUTPUT AS FILE 1%\n20 END\n')
                runtime.run()
            finally:
                runtime.close_all_files()
            self.assertTrue((root / "empty.dat").exists())
            self.assertEqual((root / "empty.dat").read_bytes(), b"")

    def test_open_output_creates_missing_parent_for_relative_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    '10 OPEN "nested/output.dat" FOR OUTPUT AS FILE 1%\n'
                    '20 PRINT #1%, "written"\n'
                    "30 CLOSE 1%:END\n"
                )
                runtime.run()
            finally:
                runtime.close_all_files()

            self.assertEqual(
                (root / "nested" / "output.dat").read_text(encoding="utf-8"),
                "written\n",
            )

    def test_print_columns_are_independent_per_file_channel(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    '10 OPEN "a" FOR OUTPUT AS FILE 1%\n'
                    '20 OPEN "b" FOR OUTPUT AS FILE 2%\n'
                    '30 PRINT #1%, "12345";\n'
                    '40 PRINT #2%, TAB(10%);"X"\n'
                    "50 CLOSE 1%,2%:END\n"
                )
                runtime.run()
            finally:
                runtime.close_all_files()
            self.assertEqual((root / "b").read_text(encoding="utf-8"), "          X\n")

    def test_input_file_preserves_quoted_commas_and_empty_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.csv").write_text(
                'first,"quoted, value",,last\n'
                '"said ""hello""",end,\n'
                '1016,\'"SPELUNK\'\n', encoding="utf-8"
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    '10 OPEN "input.csv" FOR INPUT AS FILE 1%\n'
                    "20 INPUT #1%, A$, B$, C$, D$\n"
                    "30 INPUT #1%, E$, F$, G$\n"
                    "40 INPUT #1%, H%, I$\n"
                    "50 CLOSE 1%:END\n"
                )
                runtime.run()
            finally:
                runtime.close_all_files()

            self.assertEqual(
                [runtime.get(name) for name in ("A$", "B$", "C$", "D$")],
                ["first", "quoted, value", "", "last"],
            )
            self.assertEqual(
                [runtime.get(name) for name in ("E$", "F$", "G$")],
                ['said "hello"', "end", ""],
            )
            self.assertEqual(runtime.get("H%"), 1016)
            self.assertEqual(runtime.get("I$"), '\'"SPELUNK\'')

    def test_open_evaluates_filename_expression_starting_with_string(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    '10 OPEN "pre"+"fix.dat" FOR OUTPUT AS FILE 1%\n'
                    '20 PRINT #1%, "written"\n'
                    "30 CLOSE 1%:END\n"
                )
                runtime.run()
            finally:
                runtime.close_all_files()

            self.assertEqual(
                (root / "prefix.dat").read_text(encoding="utf-8"),
                "written\n",
            )

    def test_chain_accepts_quoted_whitespace_concatenation_and_target_line(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            chained = root / "quoted name"
            chained.mkdir()
            (chained / "second.bas").write_text(
                "10 BEFORE%=1%\n"
                "20 AFTER%=2%\n"
                "30 END\n",
                encoding="utf-8",
            )
            (root / "first.bas").write_text(
                '10 CHAIN "quoted name/"+"second" LIN% 20%\n'
                "20 ORIGINAL%=1%\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load((root / "first.bas").read_text(encoding="utf-8"))
                runtime.run()
            finally:
                runtime.close_all_files()

            self.assertEqual(runtime.get("BEFORE%"), 0)
            self.assertEqual(runtime.get("AFTER%"), 2)
            self.assertEqual(runtime.get("ORIGINAL%"), 0)

    def test_chain_accepts_filename_with_spaces_without_a_target_line(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "next program.bas").write_text(
                "10 RESULT%=17%:END\n", encoding="utf-8"
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load('10 CHAIN "next program"\n20 END\n')
            runtime.run()
            self.assertEqual(runtime.get("RESULT%"), 17)

    def test_mat_read_raises_same_data_exhaustion_error_as_read(self):
        read_runtime = BasicRuntime()
        read_runtime.load("10 DATA 1\n20 READ A%, B%:END\n")
        with self.assertRaises(RuntimeError) as read_error:
            read_runtime.run()
        self.assertIsInstance(read_error.exception.__cause__, IndexError)

        mat_runtime = BasicRuntime()
        mat_runtime.load("10 DIM A(3):DATA 1\n20 MAT READ A:END\n")
        with self.assertRaises(RuntimeError) as mat_error:
            mat_runtime.run()
        self.assertIs(type(mat_error.exception.__cause__),
                      type(read_error.exception.__cause__))

    def test_put_to_mapped_output_does_not_copy_unrelated_input_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed = BasicRuntime()
            seed.base_dir = root
            try:
                seed.load(
                    "10 DIM #1%, A%(4%)\n"
                    '20 OPEN "input.dat" FOR OUTPUT AS FILE 1%\n'
                    "30 A%(1%)=11%:CLOSE 1%:END\n"
                )
                seed.run()
            finally:
                seed.close_all_files()

            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    "10 DIM #1%, A%(4%):DIM #2%, B%(4%)\n"
                    '20 OPEN "input.dat" FOR INPUT AS FILE 1%\n'
                    '30 OPEN "output.dat" FOR OUTPUT AS FILE 2%\n'
                    "40 FIELD #2%, 4% AS VALUE$\n"
                    '50 VALUE$="data":B%(2%)=37%:PUT #2%, RECORD 1%\n'
                    "60 CLOSE 1%,2%:END\n"
                )
                runtime.run()
            finally:
                runtime.close_all_files()

            check = BasicRuntime()
            check.base_dir = root
            try:
                check.load(
                    "10 DIM #1%, B%(4%)\n"
                    '20 OPEN "output.dat" FOR INPUT AS FILE 1%\n'
                    "30 VALUE%=B%(2%):CLOSE 1%:END\n"
                )
                check.run()
            finally:
                check.close_all_files()

            self.assertEqual(check.get("VALUE%"), 37)

    def test_get_and_put_copy_record_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            writer = BasicRuntime()
            writer.base_dir = root
            try:
                writer.load(
                    '10 OPEN "records.dat" FOR OUTPUT AS FILE 1%\n'
                    "20 FIELD #1%, 4% AS VALUE$\n"
                    '30 VALUE$="copy":PUT #1%, RECORD 1%\n'
                    "40 CLOSE 1%:END\n"
                )
                writer.run()
            finally:
                writer.close_all_files()

            reader = BasicRuntime()
            reader.base_dir = root
            try:
                reader.load(
                    '10 OPEN "records.dat" FOR INPUT AS FILE 1%\n'
                    "20 FIELD #1%, 4% AS VALUE$:GET #1%, RECORD 1%\n"
                    "30 CLOSE 1%:END\n"
                )
                reader.run()
            finally:
                reader.close_all_files()

            self.assertEqual(reader.get("VALUE$"), "copy")

    def test_record_copy_preserves_source_mapped_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed = BasicRuntime()
            seed.base_dir = root
            try:
                seed.load(
                    '10 DIM #1%, A%(4%):OPEN "source.dat" FOR OUTPUT AS FILE 1%\n'
                    "20 A%(2%)=37%:CLOSE 1%:END\n"
                )
                seed.run()
            finally:
                seed.close_all_files()

            copier = BasicRuntime()
            copier.base_dir = root
            try:
                copier.load(
                    '10 DIM #2%, A%(4%):OPEN "source.dat" FOR INPUT AS FILE 1%\n'
                    '20 OPEN "copy.dat" FOR OUTPUT AS FILE 2%\n'
                    "30 FIELD #1%,512% AS IN$:FIELD #2%,512% AS OUT$\n"
                    "40 GET #1%,RECORD 1%:LSET OUT$=IN$:PUT #2%,RECORD 1%\n"
                    "50 CLOSE 1%,2%:END\n"
                )
                copier.run()
            finally:
                copier.close_all_files()

            check = BasicRuntime()
            check.base_dir = root
            try:
                check.load(
                    '10 DIM #1%, A%(4%):OPEN "copy.dat" FOR INPUT AS FILE 1%\n'
                    "20 RESULT%=A%(2%):CLOSE 1%:END\n"
                )
                check.run()
            finally:
                check.close_all_files()
            self.assertEqual(check.get("RESULT%"), 37)

    def test_get_put_preserves_binary_record_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.dat").write_bytes(b"\xff\x80AB")
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    '10 OPEN "input.dat" FOR INPUT AS FILE 1%\n'
                    '20 OPEN "output.dat" FOR OUTPUT AS FILE 2%\n'
                    "30 FIELD #1%,4% AS IN$:FIELD #2%,4% AS OUT$\n"
                    "40 GET #1%,RECORD 1%:OUT$=IN$:PUT #2%,RECORD 1%\n"
                    "50 CLOSE 1%,2%:END\n"
                )
                runtime.run()
            finally:
                runtime.close_all_files()
            self.assertEqual((root / "output.dat").read_bytes(), b"\xff\x80AB")

    def test_get_put_preserves_multibyte_record_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.dat").write_bytes("éAB".encode("utf-8"))
            runtime = BasicRuntime()
            runtime.base_dir = root
            try:
                runtime.load(
                    '10 OPEN "input.dat" FOR INPUT AS FILE 1%\n'
                    '20 OPEN "output.dat" FOR OUTPUT AS FILE 2%\n'
                    "30 FIELD #1%,4% AS IN$:FIELD #2%,4% AS OUT$\n"
                    "40 GET #1%,RECORD 1%:OUT$=IN$:PUT #2%,RECORD 1%\n"
                    "50 CLOSE 1%,2%:END\n"
                )
                runtime.run()
            finally:
                runtime.close_all_files()
            self.assertEqual(
                (root / "output.dat").read_bytes(),
                "éAB".encode("utf-8"),
            )

    def test_record_copy_does_not_discard_later_destination_array_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed = BasicRuntime()
            seed.base_dir = root
            try:
                seed.load(
                    '10 DIM #1%, A%(2%):OPEN "source.dat" FOR OUTPUT AS FILE 1%\n'
                    "20 A%(1%)=11%:CLOSE 1%:END\n"
                )
                seed.run()
            finally:
                seed.close_all_files()

            copier = BasicRuntime()
            copier.base_dir = root
            try:
                copier.load(
                    '10 DIM #2%, A%(2%):OPEN "source.dat" FOR INPUT AS FILE 1%\n'
                    '20 OPEN "destination.dat" FOR OUTPUT AS FILE 2%\n'
                    "30 FIELD #1%,512% AS IN$:FIELD #2%,512% AS OUT$\n"
                    "40 GET #1%,RECORD 1%:OUT$=IN$:PUT #2%,RECORD 1%\n"
                    "50 A%(1%)=99%:CLOSE 1%,2%:END\n"
                )
                copier.run()
            finally:
                copier.close_all_files()

            check = BasicRuntime()
            check.base_dir = root
            try:
                check.load(
                    '10 DIM #2%, A%(2%):OPEN "destination.dat" FOR INPUT AS FILE 2%\n'
                    "20 RESULT%=A%(1%):CLOSE 2%:END\n"
                )
                check.run()
            finally:
                check.close_all_files()
            self.assertEqual(check.get("RESULT%"), 99)

    def test_overwriting_mapped_file_invalidates_old_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed = BasicRuntime()
            seed.base_dir = root
            try:
                seed.load(
                    '10 DIM #1%, A%(2%):OPEN "data.dat" FOR OUTPUT AS FILE 1%\n'
                    "20 A%(1%)=99%:CLOSE 1%:END\n"
                )
                seed.run()
            finally:
                seed.close_all_files()

            overwrite = BasicRuntime()
            overwrite.base_dir = root
            try:
                overwrite.load(
                    '10 OPEN "data.dat" FOR OUTPUT AS FILE 2%\n'
                    '20 PRINT #2%, "new"\n'
                    "30 CLOSE 2%:END\n"
                )
                overwrite.run()
            finally:
                overwrite.close_all_files()

            check = BasicRuntime()
            check.base_dir = root
            try:
                check.load(
                    '10 DIM #1%, A%(2%):OPEN "data.dat" FOR INPUT AS FILE 1%\n'
                    "20 RESULT%=A%(1%):CLOSE 1%:END\n"
                )
                check.run()
            finally:
                check.close_all_files()
            self.assertEqual(check.get("RESULT%"), 0)


if __name__ == "__main__":
    unittest.main()
