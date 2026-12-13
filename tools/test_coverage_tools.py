import contextlib
import csv
import io
import tempfile
import unittest
from pathlib import Path

from check_coverage_csv import validate


class CoverageValidatorTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "coverage.csv"

    def write_csv(self, rows):
        with self.path.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "testcase",
                "name",
                "recorded",
                "new_unique",
                "cumulative_unique",
            ])
            writer.writerows(rows)

    def check_valid(self, rows):
        self.write_csv(rows)
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            validate(self.path)

        self.assertIn("RESULT: PASS", output.getvalue())

    def check_invalid(self, rows):
        self.write_csv(rows)

        with self.assertRaises(ValueError):
            validate(self.path)

    def test_valid_baseline(self):
        self.check_valid([
            [0, "start", 0, 0, 0],
            [1, "file", 4, 4, 4],
            [2, "file-repeat", 8, 0, 4],
            [3, "pipe", 4, 1, 5],
        ])

    def test_empty_csv(self):
        self.check_invalid([])

    def test_invalid_sequence(self):
        self.check_invalid([
            [0, "start", 0, 0, 0],
            [2, "file", 4, 4, 4],
        ])

    def test_negative_counter(self):
        self.check_invalid([
            [0, "start", 0, 0, 0],
            [1, "file", -1, 0, 0],
        ])

    def test_decreasing_coverage(self):
        self.check_invalid([
            [0, "start", 0, 0, 0],
            [1, "file", 4, 4, 4],
            [2, "pipe", 1, 0, 3],
        ])

    def test_invalid_cumulative(self):
        self.check_invalid([
            [0, "start", 0, 0, 0],
            [1, "file", 4, 2, 4],
        ])

    def test_new_exceeds_recorded(self):
        self.check_invalid([
            [0, "start", 0, 0, 0],
            [1, "file", 2, 3, 3],
        ])

    def test_invalid_initial_snapshot(self):
        self.check_invalid([
            [0, "start", 1, 1, 1],
        ])

    def test_repeated_coverage(self):
        self.check_valid([
            [0, "start", 0, 0, 0],
            [1, "file", 4, 4, 4],
            [2, "repeat", 8, 0, 4],
        ])


if __name__ == "__main__":
    unittest.main(verbosity=2)
