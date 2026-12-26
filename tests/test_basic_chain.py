import io
import tempfile
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime


class BasicChainTest(unittest.TestCase):
    def test_chain_from_function_honors_target_line_and_shared_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "first.bas").write_text(
                "10 X%=7\n"
                "20 DUM%=FNF%(100%)\n"
                "30 END\n"
                "100 DEF FNF%(N%)\n"
                "110 CHAIN \"second\" LIN% N%\n"
                "120 FNEND\n",
                encoding="utf-8",
            )
            (root / "second.bas").write_text(
                "100 PRINT X%\n"
                "110 X%=X%+1%\n"
                "120 END\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            runtime = BasicRuntime(stdout=output)
            runtime.base_dir = root
            runtime.load((root / "first.bas").read_text(encoding="utf-8"))
            runtime.run()

            self.assertEqual(output.getvalue().strip(), "7")
            self.assertEqual(runtime.get("X%"), 8)
            self.assertEqual(runtime.location(), (None, 0))

    def test_chain_without_line_starts_at_first_line_and_resets_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "first.bas").write_text(
                '10 READ A%\n'
                '20 CHAIN "second"\n'
                '30 X%=1%\n'
                '40 END\n'
                '50 DATA 5\n',
                encoding="utf-8",
            )
            (root / "second.bas").write_text(
                "10 READ B%:END\n"
                "20 DATA 9\n",
                encoding="utf-8",
            )
            runtime = BasicRuntime()
            runtime.base_dir = root
            runtime.load((root / "first.bas").read_text(encoding="utf-8"))
            runtime.run()
            self.assertEqual(runtime.get("A%"), 5)
            self.assertEqual(runtime.get("B%"), 9)
            self.assertEqual(runtime.get("X%"), 0)


if __name__ == "__main__":
    unittest.main()
