"""Run with python3 -m unittest discover -s tests -p 'test_minimizer.py'."""

from __future__ import annotations

import unittest

from fuzzer.grammar import Operation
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


if __name__ == "__main__":
    unittest.main()
