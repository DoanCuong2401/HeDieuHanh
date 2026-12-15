"""Run with python3 -m unittest discover -s tests -p 'test_minimizer.py'."""

from __future__ import annotations

import unittest

from fuzzer.grammar import Operation, SyscallGrammar
from fuzzer.minimizer import minimize_sequence


class MinimizerTests(unittest.TestCase):
    def test_retains_same_bug_and_preserves_input(self) -> None:
        sequence: list[Operation] = [
            {"name": "open", "args": ["fuzz.tmp", 0x202]},
            {"name": "read", "args": [3, 64]},
            {"name": "trigger_planted_bug", "args": [1, 0, 255]},
            {"name": "trigger_planted_bug", "args": [5, 1, 0]},
            {"name": "close", "args": [3]},
        ]
        original = [{"name": op["name"], "args": list(op["args"])} for op in sequence]

        def predicate(ops: list[Operation]) -> bool:
            return any(op["name"] == "trigger_planted_bug" and op["args"][0] == 1
                       for op in ops)

        reduced = minimize_sequence(sequence, predicate)
        self.assertEqual(reduced, [sequence[2]])
        self.assertTrue(predicate(reduced))
        self.assertEqual(sequence, original)
        self.assertIsNot(reduced, sequence)

    def test_dependency_and_order(self) -> None:
        sequence = ["noise", "open", "read", "close", "noise"]

        def predicate(ops: list[str]) -> bool:
            return "open" in ops and "read" in ops and ops.index("open") < ops.index("read")

        result = minimize_sequence(sequence, predicate)
        self.assertEqual(result, ["open", "read"])

    def test_blocks_include_intermediate_sizes(self) -> None:
        original = list(range(8))
        target = [0, 1, 5, 6, 7]  # Needs a 3-item deletion; sizes 4 and 2 cannot work.
        calls: list[list[int]] = []

        def predicate(ops: list[int]) -> bool:
            calls.append(list(ops))
            return ops == original or ops == target

        self.assertEqual(minimize_sequence(original, predicate), target)
        self.assertEqual([len(call) for call in calls[1:9]], [7] * 8)

    def test_single_deletion_after_block_reduction(self) -> None:
        original = list(range(8))
        intermediate = [0, 1, 6, 7]
        target = [1, 6, 7]

        def predicate(ops: list[int]) -> bool:
            return ops in (original, intermediate, target)

        self.assertEqual(minimize_sequence(original, predicate), target)

    def test_restart_single_pass_for_non_monotonic_predicate(self) -> None:
        def predicate(ops: list[int]) -> bool:
            return ops in ([0, 1, 2], [0, 1], [1])

        self.assertEqual(minimize_sequence([0, 1, 2], predicate), [1])

    def test_empty_always_true_and_irreducible(self) -> None:
        self.assertEqual(minimize_sequence([], lambda ops: True), [])
        self.assertEqual(minimize_sequence([1, 2, 3], lambda ops: True), [])
        self.assertEqual(minimize_sequence([1], lambda ops: bool(ops)), [1])
        self.assertEqual(minimize_sequence([1, 2], lambda ops: len(ops) == 2), [1, 2])

    def test_invalid_initial_sequence(self) -> None:
        for sequence in ([], [1, 2]):
            with self.subTest(sequence=sequence), self.assertRaises(ValueError):
                minimize_sequence(sequence, lambda ops: False)

    def test_predicate_errors_are_not_treated_as_reproductions(self) -> None:
        original = [1, 2]

        def predicate(ops: list[int]) -> bool:
            if len(ops) != 2:
                raise RuntimeError("runner failed")
            return True

        with self.assertRaisesRegex(RuntimeError, "runner failed"):
            minimize_sequence(original, predicate)
        self.assertEqual(original, [1, 2])

    def test_deterministic_probe_order_and_finite_reduction(self) -> None:
        def run():
            probes = []

            def predicate(ops):
                probes.append(tuple(ops))
                return 3 in ops and 7 in ops

            result = minimize_sequence(list(range(12)), predicate)
            return result, probes

        result, probes = run()
        self.assertEqual((result, probes), run())
        self.assertEqual(result, [3, 7])
        self.assertLess(len(probes), 200)
        for index in range(len(result)):
            reduced = result[:index] + result[index + 1:]
            self.assertFalse(3 in reduced and 7 in reduced)

    def test_dependency_guard_prevents_invalid_runner_calls(self) -> None:
        grammar = SyscallGrammar()
        original = [
            {"name": "fork", "args": []},
            {"name": "open", "args": ["fuzz.tmp", 0x202]},
            {"name": "write", "args": [3, "fault", 5]},
            {"name": "close", "args": [3]},
        ]
        executed = []

        def valid(ops):
            try:
                return grammar.validate_workload(ops)
            except ValueError:
                return False

        def predicate(ops):
            self.assertTrue(grammar.validate_workload(ops))
            executed.append(ops)
            return any(op["name"] == "write" for op in ops)

        result = minimize_sequence(original, predicate, is_valid=valid)
        self.assertEqual(result, original[1:3])
        self.assertTrue(executed)
        with self.assertRaisesRegex(ValueError, "original sequence must be valid"):
            minimize_sequence(original[2:], predicate, is_valid=valid)

    def test_explicit_identity_rejects_a_different_failure(self) -> None:
        # Both outcomes satisfy a broad failure predicate, but only the first
        # observed failure may be retained by the reducer.
        def identity(ops):
            if "fault-A" in ops:
                return "A"
            return "B" if "fault-B" in ops else None

        result = minimize_sequence(
            ["noise", "fault-A", "fault-B"],
            lambda ops: identity(ops) is not None,
            failure_key=identity,
        )
        self.assertEqual(result, ["fault-A"])

    def test_nested_input_isolated_from_callback_mutation(self) -> None:
        original = [{"name": "write", "args": [3, "data", 4]}]

        def predicate(ops):
            matches = bool(ops)
            if ops:
                ops[0]["args"].clear()
                ops.clear()
            return matches

        result = minimize_sequence(original, predicate)
        self.assertEqual(result, original)
        self.assertEqual(original[0]["args"], [3, "data", 4])
        result[0]["args"].clear()
        self.assertEqual(original[0]["args"], [3, "data", 4])

    def test_invalid_types_and_callback_exceptions(self) -> None:
        for sequence in (None, "steps", {1, 2}, {"step": 1}):
            with self.subTest(sequence=sequence), self.assertRaises(ValueError):
                minimize_sequence(sequence, lambda ops: True)
        for predicate in (None, lambda ops: 1, lambda ops: object()):
            with self.subTest(predicate=predicate), self.assertRaises(TypeError):
                minimize_sequence([], predicate)
        with self.assertRaises(TypeError):
            minimize_sequence([], lambda ops: True, is_valid=lambda ops: 1)
        with self.assertRaises(TypeError):
            minimize_sequence([], lambda ops: True, failure_key=42)

        def fail(ops):
            raise RuntimeError("callback failed")

        for kwargs in ({"is_valid": fail}, {"failure_key": fail}):
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(RuntimeError, "callback failed"):
                minimize_sequence([1], lambda ops: True, **kwargs)

    def test_empty_sequence_with_guards(self) -> None:
        self.assertEqual(minimize_sequence(
            (), lambda ops: True, is_valid=lambda ops: True,
            failure_key=lambda ops: "empty-failure",
        ), [])
        with self.assertRaises(ValueError):
            minimize_sequence([], lambda ops: True, is_valid=lambda ops: False)


if __name__ == "__main__":
    unittest.main()
