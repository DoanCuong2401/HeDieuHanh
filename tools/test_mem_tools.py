import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent

FIELDS = [
    "total_pages",
    "free_pages",
    "allocated_pages",
    "alloc_count",
    "free_count",
    "peak_allocated",
]


class MemoryToolsTests(unittest.TestCase):

    def run_tool(self, tool, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stats.csv"

            with path.open("w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(FIELDS)
                writer.writerows(rows)

            return subprocess.run(
                [sys.executable, str(TOOLS / tool), str(path)],
                capture_output=True,
                text=True,
            )

    def test_valid_statistics(self):
        result = self.run_tool(
            "check_mem_stats.py",
            [
                [100, 100, 0, 0, 0, 0],
                [100, 97, 3, 3, 0, 3],
                [100, 100, 0, 3, 3, 3],
            ],
        )
        self.assertEqual(result.returncode, 0)

    def test_invalid_total(self):
        result = self.run_tool(
            "check_mem_stats.py",
            [[100, 90, 3, 3, 0, 3]],
        )
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_counters(self):
        result = self.run_tool(
            "check_mem_stats.py",
            [[100, 97, 3, 5, 0, 3]],
        )
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_peak(self):
        result = self.run_tool(
            "check_mem_stats.py",
            [[100, 97, 3, 3, 0, 2]],
        )
        self.assertNotEqual(result.returncode, 0)

    def test_empty_statistics(self):
        result = self.run_tool(
            "check_mem_stats.py", []
        )
        self.assertNotEqual(result.returncode, 0)

    def test_successful_recovery(self):
        result = self.run_tool(
            "check_mem_recovery.py",
            [
                [100, 100, 0, 0, 0, 0],
                [100, 97, 3, 3, 0, 3],
                [100, 100, 0, 3, 3, 3],
            ],
        )
        self.assertEqual(result.returncode, 0)

    def test_outstanding_allocation(self):
        result = self.run_tool(
            "check_mem_recovery.py",
            [
                [100, 100, 0, 0, 0, 0],
                [100, 99, 1, 3, 2, 3],
            ],
        )
        self.assertNotEqual(result.returncode, 0)

    def test_insufficient_snapshots(self):
        result = self.run_tool(
            "check_mem_recovery.py",
            [[100, 100, 0, 0, 0, 0]],
        )
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
