"""Opt-in, host-only synthetic diagnostics, NOT kernel vulnerabilities.

No guest code, unsafe memory access, OS resource release or overflowing native
arithmetic is performed. Importing this module runs nothing. Use --run-all to
explicitly execute all five deterministic fixtures.
"""

import argparse
from dataclasses import asdict, dataclass
import json
from types import MappingProxyType


@dataclass(frozen=True)
class FixtureResult:
    fixture_id: str
    detected: bool
    diagnostic: str
    origin: str = "synthetic_fixture"


def _poison() -> FixtureResult:
    memory = bytearray([0xDF] * 64)
    memory[63] = 0  # Owned mock bytes, not freed memory.
    mismatch = next((i for i, value in enumerate(memory) if value != 0xDF), None)
    return FixtureResult("EDU001", mismatch == 63,
                         f"EDU001 mock poison mismatch offset={mismatch} expected=0xdf observed=0x00")


def _bounds() -> FixtureResult:
    buffer = bytearray(64)
    requested = 65
    rejected = requested > len(buffer)
    # Validation only: never perform an out-of-bounds read/write.
    return FixtureResult("EDU002", rejected and buffer == bytearray(64),
                         "EDU002 mock bounds rejected requested=65 capacity=64")


def _duplicate_release() -> FixtureResult:
    outstanding = {"mock-resource"}
    outstanding.remove("mock-resource")
    duplicate = "mock-resource" not in outstanding
    # No second remove and no OS resource release.
    return FixtureResult("EDU003", duplicate,
                         "EDU003 duplicate release rejected resource=mock-resource")


def _arithmetic() -> FixtureResult:
    maximum = (1 << 64) - 1
    count, element_size = (1 << 63) + 1, 2
    overflow = count > maximum // element_size
    # Check before multiplying or allocating; Python integers cannot wrap.
    return FixtureResult("EDU004", overflow,
                         "EDU004 checked multiplication overflow count=9223372036854775809 size=2")


def _imbalance() -> FixtureResult:
    allocated, released, expected = 2, 1, 0
    imbalance = allocated - released != expected
    # Integers model bookkeeping only; no resource is actually leaked.
    return FixtureResult("EDU005", imbalance,
                         "EDU005 resource imbalance allocated=2 released=1 expected_delta=0 outstanding=1")


FIXTURE_IDS = ("EDU001", "EDU002", "EDU003", "EDU004", "EDU005")
EXPECTED_DIAGNOSTICS = MappingProxyType({
    "EDU001": "EDU001 mock poison mismatch offset=63 expected=0xdf observed=0x00",
    "EDU002": "EDU002 mock bounds rejected requested=65 capacity=64",
    "EDU003": "EDU003 duplicate release rejected resource=mock-resource",
    "EDU004": "EDU004 checked multiplication overflow count=9223372036854775809 size=2",
    "EDU005": "EDU005 resource imbalance allocated=2 released=1 expected_delta=0 outstanding=1",
})
_CHECKS = dict(zip(FIXTURE_IDS, (_poison, _bounds, _duplicate_release, _arithmetic, _imbalance)))


def run_fixture(fixture_id: str, *, enabled: bool = False) -> FixtureResult:
    if enabled is not True:
        raise ValueError("synthetic fixtures are disabled; explicitly set enabled=True")
    if not isinstance(fixture_id, str) or fixture_id not in _CHECKS:
        raise ValueError("unknown synthetic fixture ID")
    return _CHECKS[fixture_id]()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-all", action="store_true", help="opt in to host-only checks")
    options = parser.parse_args()
    if not options.run_all:
        parser.error("fixtures disabled; --run-all is required")
    results = [run_fixture(fixture_id, enabled=True) for fixture_id in FIXTURE_IDS]
    print(json.dumps([asdict(result) for result in results], sort_keys=True, indent=2))
    if not all(result.detected for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
