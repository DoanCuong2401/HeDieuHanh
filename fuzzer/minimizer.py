"""Deterministic deletion-based reduction of reproducible test scenarios."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from copy import deepcopy
from typing import TypeVar


T = TypeVar("T")


def minimize_sequence(
    sequence: Sequence[T], predicate: Callable[[list[T]], bool], *,
    is_valid: Callable[[list[T]], bool] | None = None,
    failure_key: Callable[[list[T]], object] | None = None,
) -> list[T]:
    """Return the shortest satisfying subsequence found by greedy deletion.

    First remove individual operations, then contiguous blocks of size
    len(current)//2 down to 1 (including intermediate sizes). After each
    accepted deletion, restart scanning that size because earlier candidates
    may now succeed. Relative order of retained operations is preserved.

    Callbacks must be deterministic and reset external test state between calls.
    is_valid optionally rejects dependency-invalid candidates BEFORE predicate
    execution. It must return False, not raise, for ordinary invalid candidates.
    Without it, predicate must reject invalid scenarios itself. Both callbacks
    must return actual booleans (not truthy runner-result objects).
    failure_key optionally evaluates the original failure's identity and rejects
    otherwise-matching candidates with a different key. This callback is called
    only after predicate succeeds; it may require another fresh runner execution.
    Without it, predicate must match the SAME outcome, not merely any failure.
    Exceptions propagate; the original scenario must satisfy the predicate or
    ValueError is raised. Empty candidates are allowed, including a result [].

    Inputs and callback arguments are deep-copied, including nested operations,
    so a callback cannot mutate the original or the retained candidate. Elements
    must support deepcopy; copying errors and callback exceptions propagate.
    This is a heuristic, not a global-minimum guarantee for arbitrary predicates.
    The final size-1 pass ensures no single deletion preserves the condition.
    """
    if not isinstance(sequence, Sequence) or isinstance(sequence, (str, bytes, bytearray)):
        raise ValueError("sequence must be an ordered sequence of test steps")
    if not callable(predicate) or any(callback is not None and not callable(callback)
                                      for callback in (is_valid, failure_key)):
        raise TypeError("predicate and optional callbacks must be callable")
    current: list[T] = deepcopy(list(sequence))

    def check(callback: Callable[[list[T]], bool], candidate: list[T]) -> bool:
        result = callback(deepcopy(candidate))
        if type(result) is not bool:
            raise TypeError("predicate and is_valid must return bool")
        return result

    if is_valid is not None and not check(is_valid, current):
        raise ValueError("the original sequence must be valid")
    if not check(predicate, current):
        raise ValueError("the original sequence must satisfy predicate")
    original_key = failure_key(deepcopy(current)) if failure_key is not None else None

    def preserves_failure(candidate: list[T]) -> bool:
        if is_valid is not None and not check(is_valid, candidate):
            return False
        if not check(predicate, candidate):
            return False
        return failure_key is None or failure_key(deepcopy(candidate)) == original_key

    # Phase 1: remove single operations, keeping each successful reduction.
    index = 0
    while index < len(current):
        candidate = current[:index] + current[index + 1:]
        if preserves_failure(candidate):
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
            if preserves_failure(candidate):
                current = candidate
                index = 0
            else:
                index += 1
        block_size -= 1

    # Every accepted candidate is strictly shorter. Rejected candidates advance
    # the index; block sizes decrease. Finite inputs and terminating callbacks
    # therefore terminate without relying on a retry limit.
    return current
