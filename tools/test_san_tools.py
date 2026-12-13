import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent


class SanitizerToolsTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, tool, *args):
        return subprocess.run(
            [sys.executable, str(TOOLS / tool), *map(str, args)],
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_missing_arguments(self):
        for tool in ("san_log_parser.py", "san_summary.py"):
            result = self.run_tool(tool)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Usage:", result.stderr)

    def test_missing_log(self):
        result = self.run_tool(
            "san_log_parser.py",
            self.root / "missing.log",
        )
        self.assertNotEqual(result.returncode, 0)

    def test_empty_log(self):
        path = self.root / "empty.log"
        path.touch()

        result = self.run_tool(
            "san_log_parser.py", path, "EMPTY"
        )

        self.assertEqual(result.returncode, 0)

        data = json.loads(result.stdout)

        self.assertEqual(data["status"], "INCOMPLETE")
        self.assertFalse(data["run_completed"])
        self.assertEqual(data["event_count"], 0)

    def test_empty_directory(self):
        result = self.run_tool(
            "san_summary.py", self.root
        )
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_json(self):
        path = self.root / "invalid.json"
        path.write_text("invalid json")

        result = self.run_tool(
            "san_summary.py", self.root
        )
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_event_count(self):
        path = self.root / "invalid.json"

        path.write_text(json.dumps({
            "testcase_id": "INVALID",
            "event_count": -1,
            "events": [],
        }))

        result = self.run_tool(
            "san_summary.py", self.root
        )
        self.assertNotEqual(result.returncode, 0)

    def test_incomplete_summary(self):
        path = self.root / "incomplete.json"

        path.write_text(json.dumps({
            "testcase_id": "EMPTY",
            "event_count": 0,
            "events": [],
            "status": "INCOMPLETE",
            "run_completed": False,
        }))

        result = self.run_tool(
            "san_summary.py", self.root
        )

        self.assertEqual(result.returncode, 0)
        self.assertIn("Incomplete runs: 1", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
