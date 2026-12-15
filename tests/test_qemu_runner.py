"""Pipe/process lifecycle checks without requiring a RISC-V toolchain or QEMU."""

import signal
import subprocess
import sys
import unittest
from unittest.mock import patch

from fuzzer.qemu_runner import extract_pcs, run_qemu


class QemuRunnerTests(unittest.TestCase):
    def fake_qemu(self, source, **kwargs):
        popen = subprocess.Popen

        def launch(argv, **options):
            self.assertIn("-snapshot", argv)
            self.assertIs(options["stderr"], subprocess.STDOUT)
            return popen([sys.executable, "-u", "-c", source], **options)

        with patch("fuzzer.qemu_runner.subprocess.Popen", side_effect=launch):
            return run_qemu(**kwargs)

    def test_commands_prompts_merged_logs_and_clean_exit(self):
        result = self.fake_qemu(
            r"""
import os, sys, time
os.write(1, b'boot\n$')
time.sleep(0.02)
os.write(1, b' ')
for expected in (b'echo hello\n', b'usertests -q\n'):
    actual = sys.stdin.buffer.readline()
    assert actual == expected, (actual, expected)
    os.write(1, actual + b'pc=0x80001234\n')
    os.write(2, b'sepc=0x80005678\n')
    os.write(1, b'$ ')
assert os.read(0, 2) == b'\x01x'
os.write(1, b'QEMU: Terminated\n')
""",
            commands="echo hello\nusertests -q\n", timeout=5,
        )
        self.assertEqual(result.exit_code, 0)
        self.assertFalse(result.timed_out)
        self.assertEqual(result.pcs, [0x80001234, 0x80005678] * 2)
        self.assertIn("usertests -q", result.stdout)
        self.assertTrue(result.stdout.endswith("QEMU: Terminated\n"))

    def test_premature_exit_and_large_output(self):
        result = self.fake_qemu(
            "import os; os.write(1, b'x' * 200000); "
            "os.write(2, b'\\nboot failed\\n'); raise SystemExit(7)",
            commands=["unused"], timeout=5,
        )
        self.assertEqual(result.exit_code, 7)
        self.assertFalse(result.timed_out)
        self.assertEqual(result.stdout, "x" * 200000 + "\nboot failed\n")
        self.assertEqual(result.pcs, [])

    def test_timeout_captures_partial_log(self):
        result = self.fake_qemu(
            "import os, time; os.write(1, b'panic: sepc=0x80000000\\n'); time.sleep(30)",
            timeout=0.3, shutdown_timeout=0.3,
        )
        self.assertTrue(result.timed_out)
        self.assertEqual(result.exit_code, -signal.SIGTERM)
        self.assertEqual(result.pcs, [0x80000000])

    def test_timeout_kills_unresponsive_process(self):
        result = self.fake_qemu(
            "import os, signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            "os.write(1, b'hung\\n'); time.sleep(30)",
            timeout=0.3, shutdown_timeout=0.1,
        )
        self.assertTrue(result.timed_out)
        self.assertEqual(result.exit_code, -signal.SIGKILL)
        self.assertEqual(result.stdout, "hung\n")

    def test_extract_only_labelled_hex_pcs(self):
        log = (
            "pc=0x80000000 sepc 0000000080000010 mepc: 0XABC\n"
            "pc=0x80000000 address=0x123 scause=0xf notpc=0x44\n"
        )
        self.assertEqual(extract_pcs(log), [0x80000000, 0x80000010, 0xABC, 0x80000000])

    def test_reject_invalid_options_before_launch(self):
        for options in (
            {"timeout": 0}, {"timeout": float("nan")}, {"cpus": 0},
            {"shutdown_timeout": -1}, {"commands": ["a\nb"]},
            {"commands": ["\x01x"]}, {"commands": ["x" * 127]},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                run_qemu(**options)


if __name__ == "__main__":
    unittest.main()
