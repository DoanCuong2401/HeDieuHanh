"""Demo orchestration uses MOCK QEMU observations, never real measurement data."""

import contextlib
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fuzzer.qemu_runner import QemuResult
from fuzzer.results import CoverageTrace, RunResult
from scripts.demo_reliability import run_demo


class ReliabilityDemoTests(unittest.TestCase):
    def normal(self):
        return QemuResult("README 2 2 2441\nhello\nfork test OK\nALL TESTS PASSED\n", 0, [])

    def test_separate_normal_measurements_and_synthetic_fixtures(self):
        def fake_runner(operations):
            returns = {3: (3, 16, 0), 4: (0, 0, 0, 0), 2: (5, 212992)}[len(operations)]
            return RunResult(frozenset({"mock-site-a->mock-site-b"}), stdout="mock explicit records",
                             guest_exit=0, traces=tuple(CoverageTrace(4, i, (1, 2), True) for i in range(len(operations))),
                             returns=tuple(enumerate(returns)), pcs=(1, 2), origin="qemu",
                             coverage_kind="selected_hook_transitions")
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()), \
             patch("scripts.demo_reliability._hash", return_value="mock hash"), \
             patch("scripts.demo_reliability.run_qemu", return_value=self.normal()) as qemu, \
             patch("scripts.demo_reliability.Xv6Runner") as runner:
            runner.return_value.side_effect = fake_runner
            output, summary = run_demo(Path(directory), build=False)
            self.assertEqual(summary["status"], "PASS")
            self.assertIsNone(summary["normal"]["coverage"])
            self.assertEqual(summary["measured"]["cumulative_transitions"], 1)  # Union, not sum.
            self.assertEqual(len(summary["synthetic_fixtures"]), 5)
            self.assertTrue(summary["normal_disk_unchanged"])
            self.assertEqual(qemu.call_args.kwargs["cpus"], 3)
            coverage_dir = Path(directory) / summary["paths"]["coverage"]
            with (coverage_dir / "measured_coverage.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([row["total_cov_edges"] for row in rows], ["1", "1", "1"])
            self.assertTrue(all(row["origin"] == "qemu" for row in rows))
            self.assertFalse(summary["measured"]["full_kernel_coverage"])
            self.assertEqual(json.loads((output / "summary.json").read_text())["status"], "PASS")
            self.assertEqual(set(summary["paths"]), {"logs", "coverage", "fixtures", "reproducers", "replay", "reports"})
            self.assertTrue(all((Path(directory) / path).is_dir() for path in summary["paths"].values()))
            for category in ("fixtures", "reproducers", "replay"):
                self.assertEqual(len(list((Path(directory) / summary["paths"][category]).glob("*.json"))), 5)

    def test_failed_normal_run_saves_evidence_without_fabricating_plot(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()), \
             patch("scripts.demo_reliability._hash", return_value="mock hash"), \
             patch("scripts.demo_reliability.run_qemu", return_value=QemuResult("boot failure", 7, [])), \
             patch("scripts.demo_reliability.Xv6Runner") as runner:
            output, summary = run_demo(Path(directory), build=False)
            self.assertEqual(summary["status"], "FAIL")
            self.assertEqual(summary["failed_stage"], "normal workloads")
            logs = Path(directory) / summary["paths"]["logs"]
            coverage = Path(directory) / summary["paths"]["coverage"]
            self.assertEqual((logs / "normal_console.log").read_text(), "boot failure")
            self.assertFalse((coverage / "measured_coverage.csv").exists())
            self.assertFalse((coverage / "measured_coverage.png").exists())
            runner.assert_not_called()

    def test_skip_measured_means_no_curve_not_zero_coverage(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()), \
             patch("scripts.demo_reliability._hash", return_value="mock hash"), \
             patch("scripts.demo_reliability.run_qemu", return_value=self.normal()):
            first, summary = run_demo(Path(directory), build=False, measure=False)
            second, _ = run_demo(Path(directory), build=False, measure=False)
            self.assertNotEqual(first, second)
            self.assertEqual(summary["status"], "PASS")
            self.assertEqual(summary["measured"]["status"], "NOT_RUN")
            self.assertFalse((Path(directory) / summary["paths"]["coverage"] / "measured_coverage.png").exists())
            self.assertEqual(len(summary["synthetic_fixtures"]), 5)

    def test_invalid_deadline_rejected_before_creating_output(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory) / "not-created"
            with self.assertRaises(ValueError):
                run_demo(parent, normal_timeout=True)
            self.assertFalse(parent.exists())


if __name__ == "__main__":
    unittest.main()
