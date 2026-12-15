"""Interface/configuration tests; QEMU execution is mocked in this file."""

import csv
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from fuzzer.fuzzer import RunResult, run, simulate
from fuzzer.grammar import MAX_OPERATIONS
from fuzzer.qemu_runner import QemuResult, run_qemu
from fuzzer.xv6_runner import RunResult as GuestResult, Xv6Runner, classify_result, encode_operations


class RunnerInterfaceTests(unittest.TestCase):
    def test_shared_result_type_and_explicit_provenance(self):
        self.assertIs(RunResult, GuestResult)
        simulated = simulate([])
        observed = classify_result(QemuResult("FUZZ_DONE status=0\n", 0, []), [])
        self.assertEqual((simulated.origin, simulated.coverage_kind),
                         ("simulation", "synthetic_labels"))
        self.assertEqual((observed.origin, observed.coverage_kind),
                         ("qemu", "selected_hook_transitions"))
        self.assertEqual(observed.coverage, frozenset())

    def test_simulated_campaign_metadata_and_existing_cases_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases = root / "cases"
            cases.mkdir()
            sentinel = cases / "case_000001.json"
            sentinel.write_text("existing case", encoding="utf-8")
            total, found = run(20, 42, root / "progress.csv", cases)
            self.assertGreater(total, 0)
            self.assertGreater(found, 0)
            self.assertEqual(sentinel.read_text(), "existing case")
            with (root / "progress.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[-1]["iter"], "20")
            self.assertTrue(all(row["origin"] == "simulation" for row in rows))
            payload = json.loads((cases / "case_000002.json").read_text())
            self.assertEqual(payload["coverage_kind"], "synthetic_labels")
            self.assertEqual(simulate(payload["operations"]).case_id, payload["case_id"])

    def test_zero_iteration_campaign_and_bad_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(run(0, 1, root / "empty.csv", root / "cases"), (0, 0))
            for kwargs in ({"iters": True}, {"iters": 1.5}, {"iters": -1},
                           {"length": True}, {"length": MAX_OPERATIONS + 1},
                           {"runner": None}, {"origin": []}, {"origin": "synthetic_fixture"}):
                args = dict(iters=1, seed=1, log=root / "bad.csv", out_dir=root / "cases")
                args.update(kwargs)
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    run(**args)
            self.assertFalse((root / "bad.csv").exists())

    def test_mixed_origins_and_runner_failures_not_saved_as_cases(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def wrong_origin(ops):
                return RunResult(frozenset(), "invented", origin="qemu",
                                 coverage_kind="selected_hook_transitions")
            with self.assertRaisesRegex(ValueError, "provenance"):
                run(1, 1, root / "mixed.csv", root / "cases", wrong_origin)
            def broken(ops):
                raise RuntimeError("host launch failed")
            with self.assertRaisesRegex(RuntimeError, "host launch failed"):
                run(1, 1, root / "failed.csv", root / "cases", broken)
            self.assertEqual(list((root / "cases").iterdir()), [])

    def test_encoder_rejects_malformed_and_oversized_scenarios(self):
        for scenario in (
            None, "fork", [{"name": "unknown", "args": []}],
            [{"name": "fork", "args": [0]}],
            [{"name": "read", "args": [False, 1]}],
            [{"name": "open", "args": ["", 0]}],
            [{"name": "open", "args": ["bad\0path", 0]}],
            [{"name": "write", "args": [1, "x" * 65536, 1]}],
            [{"name": "fork", "args": []}] * (MAX_OPERATIONS + 1),
            [{"name": "write", "args": [1, "x" * 65535, 1]}] * 2,
        ):
            with self.subTest(size=type(scenario)), self.assertRaises(ValueError):
                encode_operations(scenario)

    def test_low_level_bad_configuration_never_launches(self):
        for kwargs in (
            {"timeout": True}, {"timeout": "5"}, {"timeout": None}, {"timeout": 10**400},
            {"shutdown_timeout": float("inf")}, {"cpus": True}, {"cpus": 9},
            {"commands": None}, {"commands": b"echo hi"},
            {"commands": {"echo hi"}}, {"commands": "echo\vhello"},
            {"commands": ["\ud800"]}, {"stop_pattern": "panic"},
            {"stop_pattern": b"["}, {"stop_pattern": b""},
            {"qemu_binary": ""}, {"qemu_binary": "bad\0name"},
            {"kernel": None}, {"disk_image": "bad\0disk"},
        ):
            with self.subTest(kwargs=kwargs), patch("fuzzer.qemu_runner.subprocess.Popen") as launch:
                with self.assertRaises(ValueError):
                    run_qemu(**kwargs)
                launch.assert_not_called()

    def test_adapter_validation_precedes_build(self):
        for kwargs in ({"timeout": True}, {"timeout": "5"}, {"build": 1},
                       {"root": 12}, {"runs_dir": False}, {"qemu_binary": ""}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Xv6Runner(**kwargs)
        runner = Xv6Runner()
        with patch.object(runner, "prepare") as prepare:
            with self.assertRaises(ValueError):
                runner([{"name": "fixture", "args": []}])
            prepare.assert_not_called()

    def test_adapter_private_scenarios_and_failure_reporting(self):
        ops = [{"name": "fork", "args": []}]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            disk = root / "fs.img"
            disk.write_bytes(b"preserve normal disk")
            runner = Xv6Runner(root=root, build=False, runs_dir="observations")
            valid = QemuResult("FUZZ_RET index=0 value=5\nFUZZ_DONE status=0\n", 0, [])
            images = []
            def mkfs(argv, **kwargs):
                stage = kwargs["cwd"]
                self.assertEqual((stage / "scenario").read_bytes(), encode_operations(ops))
                images.append(stage)
                return subprocess.CompletedProcess(argv, 0, stdout="")
            with patch.object(runner, "prepare"), \
                 patch("fuzzer.xv6_runner.subprocess.run", side_effect=mkfs), \
                 patch("fuzzer.xv6_runner.run_qemu", return_value=valid) as qemu:
                self.assertEqual(runner(ops).origin, "qemu")
                self.assertEqual(runner(ops).guest_exit, 0)
                self.assertEqual(qemu.call_args.kwargs["cpus"], 1)
                qemu.return_value = QemuResult("FUZZ_DONE status=0\n", 0, [])
                with self.assertRaisesRegex(RuntimeError, "ordered syscall return"):
                    runner(ops)
                qemu.return_value = QemuResult("boot failure", 7, [])
                with self.assertRaisesRegex(RuntimeError, "qemu_error"):
                    runner(ops)
            self.assertEqual(len(set(images)), 4)
            self.assertTrue(all(not stage.exists() for stage in images))
            self.assertEqual(disk.read_bytes(), b"preserve normal disk")
            records = [json.loads(path.read_text()) for path in (root / "observations").glob("*.json")]
            self.assertTrue(all(record["origin"] == "qemu" for record in records))
            self.assertTrue(any(record["status"] == "qemu_error" for record in records))

    def test_build_failure_does_not_mark_adapter_prepared(self):
        runner = Xv6Runner()
        failed = subprocess.CompletedProcess([], 2, stdout="compiler failure")
        with patch("fuzzer.xv6_runner.subprocess.run", return_value=failed) as build:
            with self.assertRaisesRegex(RuntimeError, "compiler failure"):
                runner.prepare()
            self.assertIn("PLANTED_BUG_MASK=0", build.call_args.args[0])
            self.assertFalse(runner._prepared)

    def test_replay_cannot_mislabel_qemu_cases_as_simulation(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            case = Path(directory) / "case.json"
            case.write_text(json.dumps({"origin": "qemu", "operations": []}))
            result = subprocess.run(["bash", str(root / "scripts/replay_bug.sh"), str(case)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("simulation-only", result.stderr)
            case.write_text(json.dumps({"origin": "simulation", "operations": []}))
            result = subprocess.run(["bash", str(root / "scripts/replay_bug.sh"), str(case)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertIn("origin=simulation", result.stdout)

    def test_build_and_mkfs_timeouts_are_infrastructure_errors(self):
        runner = Xv6Runner()
        timeout = subprocess.TimeoutExpired(["make"], 180, output=b"partial build log")
        with patch("fuzzer.xv6_runner.subprocess.run", side_effect=timeout):
            with self.assertRaisesRegex(RuntimeError, "build timed out.*partial build log"):
                runner.prepare()
        timeout = subprocess.TimeoutExpired(["mkfs"], 10, output=b"partial mkfs log")
        with patch.object(runner, "prepare"), \
             patch("fuzzer.xv6_runner.subprocess.run", side_effect=timeout):
            with self.assertRaisesRegex(RuntimeError, "mkfs timed out.*partial mkfs log"):
                runner([])


if __name__ == "__main__":
    unittest.main()
