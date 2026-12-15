"""Run with python3 -m unittest discover -s tests -p 'test_grammar.py'."""

from __future__ import annotations

import json
import random
import unittest

from fuzzer.grammar import (
    DEFAULT_BOUNDARY_VALUES, MAX_OPERATIONS, SYSCALLS, SyscallGrammar,
    serialize_operations,
)
from fuzzer.xv6_runner import encode_operations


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

    def test_generated_workloads_validate_and_encode(self) -> None:
        # Normal-sized, nonnegative arguments as well as boundary-fuzz inputs
        # must be accepted by the actual guest wire encoder, not just JSON.
        for seed in range(20):
            for boundaries in ((0, 1, 16, 64), DEFAULT_BOUNDARY_VALUES):
                with self.subTest(seed=seed, boundaries=boundaries):
                    grammar = SyscallGrammar(seed=seed, boundary_values=boundaries)
                    operations = grammar.generate(64)
                    self.assertTrue(grammar.validate_workload(operations))
                    wire = encode_operations(operations)
                    self.assertEqual(wire[:4], b"XFU1")
                    self.assertEqual(int.from_bytes(wire[4:8], "little"), 64)
                    self.assertEqual(json.loads(serialize_operations(operations)), operations)

    def test_fd_reuse_pipe_endpoints_and_invalid_dependencies(self) -> None:
        grammar = SyscallGrammar()
        workload = [
            {"name": "open", "args": ["fuzz.tmp", 0x202]},  # fd 3
            {"name": "close", "args": [3]},
            {"name": "pipe", "args": []},  # reuses fd 3, then fd 4
            {"name": "read", "args": [3, 0]},
            {"name": "write", "args": [4, "x", 1]},
            {"name": "fork", "args": []},  # parent's FDs are unchanged
            {"name": "close", "args": [3]},
            {"name": "close", "args": [4]},
        ]
        self.assertTrue(grammar.validate_workload(workload))
        self.assertEqual(grammar.open_fds, [0, 1, 2])
        for invalid in (
            workload[1:],  # use before acquisition
            workload + [{"name": "close", "args": [4]}],
            workload[:3] + [{"name": "write", "args": [3, "x", 1]}],
            workload[:3] + [{"name": "read", "args": [4, 1]}],
            [{"name": "fork", "args": [1]}],
            [{"name": "unknown", "args": []}],
            [{"name": "open", "args": ["README", 4]}],
            [{"name": "read", "args": [0, "1"]}],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                grammar.validate_workload(invalid)
        with self.assertRaises(ValueError):
            SyscallGrammar(max_fds=4).validate_workload([{"name": "pipe", "args": []}])

    def test_limits_and_invalid_requests_do_not_advance_stream(self) -> None:
        grammar = SyscallGrammar(seed=12, max_operations=3)
        peer = SyscallGrammar(seed=12, max_operations=3)
        for length in (-1, 4, MAX_OPERATIONS + 1, True, 1.5, "2", None):
            with self.subTest(length=length), self.assertRaises(ValueError):
                grammar.generate(length)
        self.assertEqual(grammar.generate(3), peer.generate(3))
        with self.assertRaises(ValueError):
            grammar.next_operation()
        grammar.reset()
        peer.reset()
        self.assertEqual(grammar.next_operation(), peer.next_operation())
        with self.assertRaises(ValueError):
            grammar.reset(seed=True)
        self.assertEqual(grammar.next_operation(), peer.next_operation())
        with self.assertRaises(ValueError):
            grammar.validate_workload([{"name": "fork", "args": []}] * 4)

    def test_strict_configuration_validation(self) -> None:
        for kwargs in (
            {"seed": True}, {"seed": "1"}, {"max_fds": 17},
            {"max_fds": 2.5}, {"max_fds": True},
            {"max_operations": 0}, {"max_operations": MAX_OPERATIONS + 1},
            {"max_operations": False}, {"paths": "README"},
            {"paths": ["bad\0path"]}, {"paths": ["\ud800"]},
            {"write_data": 1}, {"write_data": "é" * 32768},
            {"open_flags": [True]}, {"open_flags": [4]},
            {"open_flags": ["0"]}, {"initial_fds": [[]]},
            {"initial_fds": [True]}, {"boundary_values": [False]},
            {"boundary_values": {1, 2}}, {"hex_constants": [True]},
            {"commands": []}, {"commands": {"x": ["abc"]}},
            {"commands": {"x": [[True]]}}, {"commands": {"x\0": []}},
            {"commands": {"x": [["\ud800"]]}},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SyscallGrammar(**kwargs)

    def test_canonical_serialization_and_command_mapping_order(self) -> None:
        commands = {"z": ((1, 2),), "a": ()}
        first = SyscallGrammar(seed=3, commands=commands)
        second = SyscallGrammar(seed=3, commands=dict(reversed(list(commands.items()))))
        operations = first.generate(100)
        self.assertEqual(serialize_operations(operations),
                         serialize_operations(second.generate(100)))
        self.assertTrue(first.validate_workload(operations))
        self.assertEqual(serialize_operations([{"name": "open", "args": ["é", 0]}]),
                         '[{"args":["é",0],"name":"open"}]')
        self.assertEqual(serialize_operations([{"args": [], "name": "fork"}]),
                         serialize_operations([{"name": "fork", "args": []}]))
        for invalid in (
            "fork", [{"name": "fork"}], [{"name": "fork", "args": (), "extra": 1}],
            [{"name": "fork", "args": [True]}],
            [{"name": "write", "args": [1, float("nan"), 1]}],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                serialize_operations(invalid)

    def test_binary_write_payload_is_not_a_c_string(self) -> None:
        grammar = SyscallGrammar(write_data="a\0b")
        workload = [{"name": "write", "args": [1, "a\0b", 3]}]
        self.assertTrue(grammar.validate_workload(workload))
        self.assertEqual(json.loads(serialize_operations(workload)), workload)
        self.assertTrue(encode_operations(workload).endswith(b"a\0b"))
        writes = [op for op in grammar.generate(200) if op["name"] == "write"]
        self.assertTrue(writes)
        self.assertTrue(all(op["args"][1] == "a\0b" for op in writes))


if __name__ == "__main__":
    unittest.main()
