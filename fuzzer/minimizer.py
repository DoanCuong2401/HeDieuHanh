"""Deterministic deletion-based reduction of reproducible test scenarios."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TypeVar


T = TypeVar("T")


def minimize_sequence(
    sequence: Sequence[T], predicate: Callable[[list[T]], bool]
) -> list[T]:
    """Return the shortest satisfying subsequence found by greedy deletion.

    First remove individual operations, then contiguous blocks of size
    len(current)//2 down to 1 (including intermediate sizes). After each
    accepted deletion, restart scanning that size because earlier candidates
    may now succeed. Relative order of retained operations is preserved.

    The predicate must be deterministic, must not mutate its arguments, and
    must reset external test state between calls. It should return False for
    invalid scenarios, and match the SAME failure/outcome rather than any bug.
    Exceptions propagate; the original scenario must satisfy the predicate or
    ValueError is raised. Empty candidates are allowed, including a result [].

    The input container is not changed; its elements are shared, not deep-copied.
    This is a heuristic, not a global-minimum guarantee for arbitrary predicates.
    The final size-1 pass ensures no single deletion preserves the condition.
    """
    current: list[T] = list(sequence)
    if not predicate(current):
        raise ValueError("the original sequence must satisfy predicate")

    # Phase 1: remove single operations, keeping each successful reduction.
    index = 0
    while index < len(current):
        candidate = current[:index] + current[index + 1:]
        if predicate(candidate):
            current = candidate
            index = 0
        else:
            index += 1

    # Phase 2: try every contiguous window at each decreasing block size.
    # Size 1 is deliberately revisited: a block removal may unlock a single
    # deletion that was impossible during phase 1 (non-monotonic predicates).
    block_size = len(current) // 2
    while block_size >= 1:
        index = 0
        while index + block_size <= len(current):
            candidate = current[:index] + current[index + block_size:]
            if predicate(candidate):
                current = candidate
                index = 0
            else:
                index += 1
        block_size -= 1

    return current
