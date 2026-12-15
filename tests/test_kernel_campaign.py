"""Campaign logic with fake guests; real QEMU runs are done by the CLI and CI."""

import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fuzzer import kernel_campaign as kc
from fuzzer.qemu_runner import QemuResult
from fuzzer.results import RunResult
from fuzzer.xv6_runner import Xv6Runner, classify_result, parse_coverage


def op(name, *args):
    return {"name": name, "args": list(args)}


class FakeRunner:
    """Mask bit 1 (KB2) fires when a scenario contains fork followed by pipe."""

    def __init__(self, *, kbug_mask, **_):
        self.mask, self.kernel = kbug_mask, "README.md"

    def prepare(self):
        pass

    def __call__(self, operations):
        names = [o["name"] for o in operations]
        hit = self.mask & 2 and "fork" in names and "pipe" in names[names.index("fork"):]
        common = dict(origin="qemu", coverage_kind="selected_hook_transitions")
        if hit:
            return RunResult(frozenset(names), "kernel_panic:x", "kernel_panic", "panic: boom\n", **common)
        return RunResult(frozenset(names), **common)


class KernelCampaignTests(unittest.TestCase):
    def test_filter_drops_only_console_and_certain_blocking(self):
        keep = kc.drop_console_and_blocking
        self.assertEqual(keep([op("read", 0, 16), op("write", 1, "fuzz", 4), op("kill", 1)]), [])
        opened = op("open", "README", 0)
        self.assertEqual(keep([opened, op("read", 3, 16), op("read", 3, -1)]),
                         [opened, op("read", 3, 16), op("read", 3, -1)])
        pipe, write, read = op("pipe"), op("write", 4, "fuzz", 16), op("read", 3, 1)
        self.assertEqual(keep([pipe, read]), [pipe])
        self.assertEqual(keep([pipe, write, read]), [pipe, write, read])
        self.assertEqual(keep([pipe, op("close", 4), read]), [pipe, op("close", 4), read])
        # A failed open does not consume the descriptor the model expected.
        missing = op("open", "fuzz.tmp", 0)
        self.assertEqual(keep([missing, pipe, read]), [missing, pipe])
        # An oversized write is a hang candidate, not something to hide.
        big = op("write", 4, "fuzz", 4096)
        self.assertEqual(keep([pipe, big]), [pipe, big])

    def test_campaign_minimizes_replays_and_attributes(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(kc, "Xv6Runner", FakeRunner):
            out = Path(directory) / "run"
            options = dict(iters=40, seed=1, length=12, timeout=1.0, jobs=3)
            summary = kc.campaign(out, kbug_mask=31, **options)
            self.assertEqual(summary["planted_defects_found"], ["KB2"])
            record = json.loads((out / "cases/KB2.json").read_text())
            self.assertEqual([o["name"] for o in record["operations"]], ["fork", "pipe"])
            self.assertEqual(record["attribution"], {"sufficient": ["KB2"], "necessary": ["KB2"]})
            self.assertTrue(record["replay"]["reproducible"] and record["replay"]["absent_from_control"])
            with (out / "coverage.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([int(r["iter"]) for r in rows], list(range(1, 41)))
            counts = [int(r["total_cov_edges"]) for r in rows]
            self.assertEqual(counts, sorted(counts))
            with self.assertRaises(FileExistsError):
                kc.campaign(out, kbug_mask=31, **options)
            control = kc.campaign(Path(directory) / "control", kbug_mask=0, **options)
            self.assertEqual(control["unique_defects"], [])

    def test_evaluation_fails_when_a_defect_is_missed(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(kc, "Xv6Runner", FakeRunner):
            out = Path(directory) / "evaluation"
            result = kc.evaluate(out, iters=40, seed=1, length=12, timeout=1.0, jobs=2)
            self.assertEqual(result["found_in_isolation"], ["KB2"])
            self.assertFalse(result["pass"])
            self.assertEqual((out / "defects.md").read_text().count("NOT FOUND"), 4)

    def test_replay_detects_wrong_identity_and_rejects_other_records(self):
        with patch.object(kc, "Xv6Runner", FakeRunner):
            operations = [op("fork"), op("pipe")]
            record = {"origin": "qemu", "case_id": "kernel_panic:other", "config": {"kbug_mask": 2},
                      "original_operations": operations, "operations": operations}
            self.assertFalse(kc.replay(record, kc.Runners(1.0))["reproducible"])
            for bad in ({}, [], {"origin": "simulation", "case_id": "x"}):
                with self.assertRaises(ValueError):
                    kc.replay(bad, kc.Runners(1.0))

    def test_console_text_before_a_record_is_ignored(self):
        log = ("KCOV_HIT pid=4 op=0 index=0 pc=0x80000010\n"
               "fuzz\0\0\x0cKCOV_HIT pid=4 op=0 index=1 pc=0x80000020\n"
               "KCOV_BEGIN pid=4 op=0 count=2 dropped=0\n"
               "KCOV_PC index=0 pc=0x80000010\nKCOV_PC index=1 pc=0x80000020\nKCOV_END\n")
        (trace,) = parse_coverage(log)
        self.assertTrue(trace.complete)
        self.assertEqual(trace.pcs, (0x80000010, 0x80000020))

    def test_leak_warning_identity_ignores_the_page_count(self):
        ids = {classify_result(QemuResult(
            f"kcov_san: WARNING page leak after scenario outstanding={n}\nFUZZ_DONE status=0\n", 0, []), []).case_id
            for n in (1, 7)}
        self.assertEqual(len(ids), 1)

    def test_mask_selects_a_separate_kernel(self):
        self.assertEqual(Xv6Runner().kernel, "kernel/fuzzkernel")
        self.assertEqual(Xv6Runner(kbug_mask=4).kernel, "kernel/bugkernel-4")
        for mask in (-1, 32, True, "1"):
            with self.assertRaises(ValueError):
                Xv6Runner(kbug_mask=mask)


if __name__ == "__main__":
    unittest.main()
