"""Opt-in minimization/replay of host-only educational fixture sequences.

Each fixture invocation is atomic: this reduces sequences of checks, not the
internal memory operations or syscall arguments of a kernel reproducer. No
QEMU/kernel path is imported. Every fixture invocation owns fresh mock state.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
from collections.abc import Sequence

from .educational_fixtures import EXPECTED_DIAGNOSTICS, FIXTURE_IDS, FixtureResult, run_fixture
from .minimizer import minimize_sequence


MAX_STEPS = 256
DEFAULT_REPETITIONS = 3
ORIGIN = "synthetic_fixture"
RECORD_TYPE = "educational_fixture_minimization"


def _enabled(enabled: bool) -> None:
    if enabled is not True:
        raise ValueError("fixture minimization/replay disabled; explicitly set enabled=True")


def _validate_sequence(sequence: object) -> None:
    if not isinstance(sequence, Sequence) or isinstance(sequence, (str, bytes, bytearray)):
        raise ValueError("fixture sequence must be an ordered sequence")
    if len(sequence) > MAX_STEPS:
        raise ValueError("fixture sequence exceeds step limit")
    for step in sequence:
        if not isinstance(step, dict) or set(step) != {"name", "args"} or not isinstance(step["args"], list):
            raise ValueError("fixture steps must contain exactly name and list args")
        name, args = step["name"], step["args"]
        if name == "noop" and args == []:
            continue
        if name == "fixture" and len(args) == 1 and isinstance(args[0], str) and args[0] in FIXTURE_IDS:
            continue
        raise ValueError("unknown fixture step, ID or arguments")


def run_sequence(sequence: Sequence[dict], *, enabled: bool = False) -> FixtureResult | None:
    """Return the first detected synthetic outcome, or None; validate all steps.

    Order matters: removing a target check can expose a different fixture's
    diagnostic. The minimizer must preserve identity, not just any detection.
    """
    _enabled(enabled)
    _validate_sequence(sequence)
    for step in sequence:
        if step["name"] == "fixture":
            result = run_fixture(step["args"][0], enabled=True)
            if result.detected:
                return result
    return None


def _identity(result: FixtureResult | None) -> tuple | None:
    if result is None or not result.detected:
        return None
    return result.origin, result.fixture_id, result.diagnostic


def original_sequence(fixture_id: str) -> list[dict]:
    if not isinstance(fixture_id, str) or fixture_id not in FIXTURE_IDS:
        raise ValueError("unknown fixture ID")
    other = FIXTURE_IDS[(FIXTURE_IDS.index(fixture_id) + 1) % len(FIXTURE_IDS)]
    return [
        {"name": "noop", "args": []},
        {"name": "noop", "args": []},
        {"name": "fixture", "args": [fixture_id]},
        {"name": "noop", "args": []},
        {"name": "fixture", "args": [other]},
        {"name": "noop", "args": []},
        {"name": "noop", "args": []},
    ]


def _observation(result: FixtureResult | None) -> dict:
    if result is None:
        raise ValueError("sequence did not reproduce a synthetic diagnostic")
    return {"origin": result.origin, "fixture_id": result.fixture_id,
            "diagnostic": result.diagnostic, "detected": result.detected}


def _confirm(original: list[dict], reduced: list[dict], fixture_id: str, repetitions: int) -> dict:
    if type(repetitions) is not int or not 2 <= repetitions <= 100:
        raise ValueError("repetitions must be an integer within [2, 100]")
    expected = (ORIGIN, fixture_id, EXPECTED_DIAGNOSTICS[fixture_id])
    before, after = [], []
    for _ in range(repetitions):
        original_result = run_sequence(original, enabled=True)
        reduced_result = run_sequence(reduced, enabled=True)
        if _identity(original_result) != expected or _identity(reduced_result) != expected:
            raise ValueError("fixture identity or expected diagnostic did not reproduce")
        before.append(_observation(original_result))
        after.append(_observation(reduced_result))
    one_deletion_minimal = all(
        _identity(run_sequence(reduced[:i] + reduced[i + 1:], enabled=True)) != expected
        for i in range(len(reduced))
    )
    if not one_deletion_minimal:
        raise ValueError("reduced sequence is not single-deletion minimal")
    return {"status": "PASS", "repetitions_per_sequence": repetitions,
            "failure_identity_preserved": True, "deterministic": True,
            "one_deletion_minimal": one_deletion_minimal,
            "original_observations": before, "reduced_observations": after}


def build_record(fixture_id: str, *, enabled: bool = False,
                 repetitions: int = DEFAULT_REPETITIONS) -> dict:
    _enabled(enabled)
    original = original_sequence(fixture_id)
    expected = (ORIGIN, fixture_id, EXPECTED_DIAGNOSTICS[fixture_id])
    reduced = minimize_sequence(
        original,
        lambda steps: run_sequence(steps, enabled=True) is not None,
        failure_key=lambda steps: _identity(run_sequence(steps, enabled=True)),
    )
    # A broad 'any detected fixture' predicate must never substitute the decoy.
    if _identity(run_sequence(reduced, enabled=True)) != expected:
        raise ValueError("minimizer changed the target failure identity")
    confirmation = _confirm(original, reduced, fixture_id, repetitions)
    return {"schema_version": 1, "origin": ORIGIN, "record_type": RECORD_TYPE,
            "fixture_id": fixture_id, "original_sequence": deepcopy(original),
            "reduced_sequence": reduced, "original_length": len(original),
            "reduced_length": len(reduced),
            "expected_diagnostic": EXPECTED_DIAGNOSTICS[fixture_id],
            "observed_diagnostic": confirmation["reduced_observations"][0]["diagnostic"],
            "reproducibility": confirmation}


def replay_record(record: object, *, enabled: bool = False) -> dict:
    """Validate saved claims against canonical IDs/diagnostics and fresh runs.

    Saved PASS/identity booleans alone are not evidence. Both original and
    reduced sequences are rerun, and all stored observations are compared.
    """
    _enabled(enabled)
    if not isinstance(record, dict) or record.get("origin") != ORIGIN or \
            record.get("record_type") != RECORD_TYPE or \
            type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        raise ValueError("unsupported synthetic fixture record/provenance/schema")
    fixture_id = record.get("fixture_id")
    if not isinstance(fixture_id, str) or fixture_id not in FIXTURE_IDS:
        raise ValueError("unknown saved fixture ID")
    expected = EXPECTED_DIAGNOSTICS[fixture_id]
    if record.get("expected_diagnostic") != expected or record.get("observed_diagnostic") != expected:
        raise ValueError("saved diagnostic does not match the canonical fixture identity")
    original, reduced = record.get("original_sequence"), record.get("reduced_sequence")
    for sequence, length_key in ((original, "original_length"), (reduced, "reduced_length")):
        if not isinstance(sequence, list):
            raise ValueError("saved sequences must be JSON lists")
        _validate_sequence(sequence)
        if type(record.get(length_key)) is not int or record[length_key] != len(sequence):
            raise ValueError("saved sequence length mismatch")
    cursor = iter(original)
    if len(reduced) > len(original) or not all(any(step == candidate for candidate in cursor) for step in reduced):
        raise ValueError("reduced sequence is not an ordered subsequence of the original")
    saved = record.get("reproducibility")
    if not isinstance(saved, dict):
        raise ValueError("missing reproducibility evidence")
    observed = _confirm(original, reduced, fixture_id, saved.get("repetitions_per_sequence"))
    # JSON booleans must really be booleans, not equal-valued numbers.
    if json.dumps(saved, sort_keys=True) != json.dumps(observed, sort_keys=True):
        raise ValueError("saved reproducibility evidence differs from fresh observations")
    return {"origin": ORIGIN, "fixture_id": fixture_id, "status": "PASS",
            "expected_diagnostic": expected, "observed_diagnostic": expected,
            "original_length": len(original), "reduced_length": len(reduced),
            "repetitions_per_sequence": observed["repetitions_per_sequence"],
            "failure_identity_preserved": True,
            "kernel_bug_reproduction": False}


def save_records(output_dir: Path, *, enabled: bool = False) -> list[Path]:
    _enabled(enabled)
    records = [build_record(fixture_id, enabled=True) for fixture_id in FIXTURE_IDS]
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for record in records:
        number = 1
        while True:
            suffix = "" if number == 1 else f"_{number:03d}"
            path = output_dir / f"{record['fixture_id']}{suffix}.json"
            try:
                stream = path.open("x", encoding="utf-8")
                break
            except FileExistsError:
                number += 1
        with stream:
            stream.write(json.dumps(record, sort_keys=True, indent=2) + "\n")
        paths.append(path)
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate-all", action="store_true", help="opt in to fixture minimization")
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/reproducers/educational"))
    options = parser.parse_args()
    if not options.generate_all:
        parser.error("fixture minimization disabled; --generate-all is required")
    for path in save_records(options.output_dir, enabled=True):
        print(path)


if __name__ == "__main__":
    main()
