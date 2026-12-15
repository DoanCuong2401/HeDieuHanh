"""Isolated protocol evidence, deliberately not an instrumented-QEMU test."""

import unittest

from fuzzer.qemu_runner import QemuResult
from fuzzer.xv6_runner import classify_result, parse_coverage


class CoverageScopeTests(unittest.TestCase):
    def test_only_explicit_kcov_records_form_coverage(self):
        log = (
            "op:read edge:fork->read special:pipe_then_negative_read\n"
            "usertrap(): sepc=0x1234 stval=0x5678\n"
            "KCOV_BEGIN pid=10 op=0 count=2 dropped=0\n"
            "KCOV_PC index=0 pc=0x80000010\n"
            "KCOV_PC index=1 pc=0x80000020\n"
            "KCOV_END\nFUZZ_DONE status=0\n"
        )
        result = classify_result(QemuResult(log, 0, [0x1234]), [])
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.pcs, (0x80000010, 0x80000020))
        self.assertEqual(result.coverage,
                         frozenset({"0000000080000010->0000000080000020"}))
        self.assertEqual(parse_coverage("sepc=0x1234 op:read edge:a->b\n"), ())

    def test_no_edges_cross_operations_or_processes_and_partial_is_marked(self):
        log = (
            "KCOV_BEGIN pid=10 op=0 count=1 dropped=0\n"
            "KCOV_PC index=0 pc=0x80000010\nKCOV_END\n"
            "KCOV_BEGIN pid=11 op=0 count=1 dropped=0\n"
            "KCOV_PC index=0 pc=0x80000020\nKCOV_END\n"
            "KCOV_HIT pid=10 op=1 index=0 pc=0x80000030\n"
            "KCOV_HIT pid=10 op=1 index=1 pc=0x80000040\n"
        )
        result = classify_result(QemuResult(log, -15, [], timed_out=True), [])
        self.assertEqual(result.status, "timeout")
        self.assertEqual(result.coverage,
                         frozenset({"0000000080000030->0000000080000040"}))
        self.assertFalse(result.traces[-1].complete)

    def test_invalid_protocol_bounds_and_disagreement_rejected(self):
        for log in (
            "KCOV_INVALID pid=10 op=0 count=18446744073709551615\n",
            "KCOV_BEGIN pid=10 op=0 count=257 dropped=0\n",
            "KCOV_BEGIN pid=10 op=0 count=1 dropped=0\nKCOV_END\n",
            "KCOV_HIT pid=10 op=0 index=256 pc=0x80000010\n",
            "KCOV_HIT pid=10 op=0 index=0 pc=0x80000010\n"
            "KCOV_BEGIN pid=10 op=0 count=1 dropped=0\n"
            "KCOV_PC index=0 pc=0x80000020\nKCOV_END\n",
        ):
            with self.subTest(log=log), self.assertRaises(ValueError):
                parse_coverage(log)


if __name__ == "__main__":
    unittest.main()
