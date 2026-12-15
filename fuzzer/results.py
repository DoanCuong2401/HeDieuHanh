"""Shared scenario result interface; provenance is separate from observations."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CoverageTrace:
    pid: int
    operation: int
    pcs: tuple[int, ...]
    complete: bool
    dropped: int = 0


@dataclass(frozen=True)
class RunResult:
    coverage: frozenset[str]
    case_id: str | None = None
    status: str = "completed"
    stdout: str = ""
    exit_code: int = 0
    guest_exit: int | None = None
    timed_out: bool = False
    panic: str | None = None
    traces: tuple[CoverageTrace, ...] = ()
    returns: tuple[tuple[int, int], ...] = ()
    pcs: tuple[int, ...] = ()
    origin: str = "simulation"
    coverage_kind: str = "synthetic_labels"
