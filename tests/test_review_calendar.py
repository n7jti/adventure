import datetime
import io
import shutil
import tempfile
import unittest
from pathlib import Path

from interpreter.basic import BasicRuntime


FIXTURES = Path(__file__).resolve().parents[1] / "adventure_pdp11_patched"


class StopAfterStartup(BaseException):
    pass


class StartupInput(io.StringIO):
    def readline(self, *args):
        line = super().readline(*args)
        if not line:
            raise StopAfterStartup()
        return line


def load_patched_runtime(date, run=True):
    directory = tempfile.TemporaryDirectory()
    root = Path(directory.name)
    for name in ("advent.bas", "advntr.bas", "advent.txt"):
        shutil.copy2(FIXTURES / name, root / name)
    runtime = BasicRuntime(
        stdin=StartupInput("n\n"),
        stdout=io.StringIO(),
    )
    runtime.base_dir = root
    runtime.source_name = str(root / "advent.bas")
    runtime.clock_date = date
    runtime.clock_seconds = 16 * 60 * 60
    runtime.load((root / "advent.bas").read_text(
        encoding="utf-8", errors="replace"
    ))
    if run:
        try:
            runtime.run(max_steps=100000)
        except StopAfterStartup:
            pass
    return directory, runtime


class ReviewCalendarTest(unittest.TestCase):
    def test_weekend_helper_recognizes_saturday_and_sunday(self):
        for date in (datetime.date(1978, 1, 7),
                     datetime.date(1978, 1, 8)):
            directory, runtime = load_patched_runtime(date, run=False)
            try:
                runtime.eval("FNDATIME%")
                self.assertEqual(runtime.eval("FNWEEK.END%(DAY%)"), -1, date)
            finally:
                runtime.close_all_files()
                directory.cleanup()

    def test_adventure_day_count_handles_modern_gregorian_dates(self):
        for date in (
            datetime.date(1999, 12, 31),
            datetime.date(2000, 1, 1),
            datetime.date(2000, 2, 29),
            datetime.date(2000, 3, 1),
            datetime.date(2026, 12, 26),
        ):
            directory, runtime = load_patched_runtime(date)
            try:
                expected = (date - datetime.date(1977, 1, 1)).days + 1
                self.assertEqual(runtime.get("DAY%"), expected, date)
            finally:
                runtime.close_all_files()
                directory.cleanup()
