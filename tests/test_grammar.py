"""Run with python3 -m unittest discover -s tests -p 'test_grammar.py'."""

from __future__ import annotations

import json
import random
import unittest

from fuzzer.grammar import DEFAULT_BOUNDARY_VALUES, SYSCALLS, SyscallGrammar


class GrammarTests(unittest.TestCase):
    def test_reproducible_stream_and_reset(self) -> None:
        first = SyscallGrammar(seed=123)
        second = SyscallGrammar(seed=123)
        initial = first.generate(100)
        self.assertEqual(initial, second.generate(100))
        self.assertEqual(first.generate(100), second.generate(100))
        first.reset()
        self.assertEqual(initial, first.generate(100))
        first.reset(seed=456)
        self.assertEqual(first.generate(100), SyscallGrammar(seed=456).generate(100))
        self.assertNotEqual(initial, SyscallGrammar(seed=456).generate(100))

    def test_fd_context_and_access_modes(self) -> None:
        grammar = SyscallGrammar(seed=17)
        seen: set[str] = set()
        # Replay independently, inferring the lowest unused FD as xv6 does.
        for _ in range(3):
            fds = {0: 0, 1: 1, 2: 1}
            for operation in grammar.generate(2000):
                self.assertEqual(set(operation), {"name", "args"})
                name, args = operation["name"], operation["args"]
                seen.add(name)
                free = [fd for fd in range(16) if fd not in fds]
                if name == "open":
                    self.assertTrue(free)
                    flags = args[1]
                    assert isinstance(flags, int)
                    fds[free[0]] = flags & 3
                elif name == "pipe":
                    self.assertGreaterEqual(len(free), 2)
                    self.assertEqual(args, [])
                    fds[free[0]], fds[free[1]] = 0, 1
                elif name in ("read", "write", "close"):
                    fd = args[0]
                    assert isinstance(fd, int)
                    self.assertIn(fd, fds)
                    if name == "read":
                        self.assertNotEqual(fds[fd], 1)
                        self.assertIn(args[1], DEFAULT_BOUNDARY_VALUES)
                    elif name == "write":
                        self.assertNotEqual(fds[fd], 0)
                        self.assertEqual(args[1], "fuzz")
                        self.assertIn(args[2], DEFAULT_BOUNDARY_VALUES)
                    else:
                        del fds[fd]
                elif name in ("kill", "sbrk"):
                    self.assertIn(args[0], DEFAULT_BOUNDARY_VALUES)
                elif name == "fork":
                    self.assertEqual(args, [])
                self.assertLessEqual(len(fds), 16)
            self.assertEqual(grammar.open_fds, sorted(fds))
        self.assertEqual(seen, set(SYSCALLS))

    def test_empty_context_and_small_fd_limit(self) -> None:
        grammar = SyscallGrammar(seed=1, initial_fds=(), max_fds=1)
        for operation in grammar.generate(500):
            self.assertNotEqual(operation["name"], "pipe")
        self.assertLessEqual(len(grammar.open_fds), 1)
        copy = grammar.open_fds
        copy.append(99)
        self.assertNotIn(99, grammar.open_fds)

    def test_configured_commands_and_hex_values(self) -> None:
        pool = [1, 2, 3, 4, 5]
        grammar = SyscallGrammar(
            seed=42,
            hex_constants=("0xffffffff", "-0x80000000", 0xFFFF, "0x0"),
            commands={"trigger_planted_bug": (pool, (0, 4096), ("marker",)),
                      "checkpoint": ()},
        )
        pool.append(999)  # Configuration must be copied, not aliased.
        expected = (*DEFAULT_BOUNDARY_VALUES, 0xFFFFFFFF, -0x80000000)
        self.assertEqual(grammar.boundary_values, expected)
        operations = grammar.generate(1000)
        custom = [op for op in operations if op["name"] == "trigger_planted_bug"]
        self.assertTrue(custom)
        for operation in custom:
            self.assertIn(operation["args"][0], range(1, 6))
            self.assertIn(operation["args"][1], (0, 4096))
            self.assertEqual(operation["args"][2], "marker")
        self.assertIn({"name": "checkpoint", "args": []}, operations)
        self.assertEqual(json.loads(json.dumps(operations)), operations)

    def test_no_global_random_side_effects(self) -> None:
        state = random.getstate()
        SyscallGrammar(seed=99).generate(100)
        self.assertEqual(random.getstate(), state)

    def test_validation_and_zero_length(self) -> None:
        self.assertEqual(SyscallGrammar().generate(0), [])
        with self.assertRaises(ValueError):
            SyscallGrammar().generate(-1)
        for kwargs in (
            {"max_fds": 0},
            {"initial_fds": (0, 0)},
            {"initial_fds": (-1,)},
            {"initial_fds": (16,)},
            {"paths": ()},
            {"open_flags": (3,)},
            {"boundary_values": ()},
            {"hex_constants": ("not-a-number",)},
            {"commands": {"open": ()}},
            {"commands": {"custom": ((),)}},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SyscallGrammar(**kwargs)


if __name__ == "__main__":
    unittest.main()
