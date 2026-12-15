"""Seeded fuzzing demo; coverage labels are simulated, not kernel edges.

Run with ``python3 fuzzer/fuzzer.py --iters 1000 --seed 0`` or as a module.
Each run starts fresh without loading old logs or cases. The CSV is replaced;
existing JSON cases are preserved by exclusive creation of new filenames.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

if __package__:
    from .grammar import Operation, SyscallGrammar
    from .minimizer import minimize_sequence
else:
    from grammar import Operation, SyscallGrammar
    from minimizer import minimize_sequence


@dataclass(frozen=True)
class RunResult:
    coverage: frozenset[str]
    case_id: str | None = None


# A replacement QEMU runner must reset guest state on EVERY call, including
# minimizer probes, and return a stable identifier for the same failure.
Runner = Callable[[Sequence[Operation]], RunResult]
LOG_INTERVAL = 100


def simulate(operations: Sequence[Operation]) -> RunResult:
    """Replay a tiny state machine with two artificial special branches.

    These are demonstration outcomes, not claims about real xv6 bugs. No host
    syscall is executed. State is local so minimization is reproducible.
    """
    coverage: set[str] = {"start"}
    forked = False
    piped = False
    previous = "start"
    for operation in operations:
        name, args = operation["name"], operation["args"]
        coverage.add(f"op:{name}")
        coverage.add(f"edge:{previous}->{name}")
        previous = name
        if name == "fork":
            forked = True
        elif name == "pipe":
            piped = True

        case_id: str | None = None
        if name == "sbrk" and args and isinstance(args[0], int):
            coverage.add("sbrk:negative" if args[0] < 0 else "sbrk:nonnegative")
            if forked and args[0] < 0:
                case_id = "fork_then_negative_sbrk"
        elif name == "read" and len(args) == 2 and isinstance(args[1], int):
            coverage.add("read:negative" if args[1] < 0 else "read:nonnegative")
            if piped and args[1] < 0:
                case_id = "pipe_then_negative_read"
        if case_id is not None:
            coverage.add(f"special:{case_id}")
            return RunResult(frozenset(coverage), case_id)
    return RunResult(frozenset(coverage))


def save_case(out_dir: Path, payload: dict[str, object], number: int) -> Path:
    """Never overwrite a previous run's case or read its contents."""
    while True:
        path = out_dir / f"case_{number:06d}.json"
        try:
            stream = path.open("x", encoding="utf-8")
        except FileExistsError:
            number += 1
            continue
        with stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        return path


def run(
    iters: int,
    seed: int,
    log: Path,
    out_dir: Path,
    runner: Runner = simulate,
) -> tuple[int, int]:
    """Return (coverage labels, unique outcomes) for this run only.

    Only generated scenarios contribute coverage; minimizer probes do not.
    Unique cases are counted by runner outcome ID, not by input sequence.
    """
    if iters < 0:
        raise ValueError("iters must be non-negative")
    grammar = SyscallGrammar(seed=seed)
    seen_coverage: set[str] = set()
    seen_cases: set[str] = set()
    log.parent.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = monotonic()

    with log.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("iter", "elapsed_sec", "total_cov_edges", "unique_cases_found"))

        def write_progress(iteration: int) -> None:
            writer.writerow((iteration, f"{monotonic() - started:.6f}",
                             len(seen_coverage), len(seen_cases)))
            stream.flush()

        write_progress(0)
        for iteration in range(1, iters + 1):
            operations = grammar.generate(length=32)
            result = runner(operations)
            seen_coverage.update(result.coverage)
            case_id = result.case_id
            if case_id is not None and case_id not in seen_cases:
                # Preserve the SAME outcome, not merely any special branch.
                minimized = minimize_sequence(
                    operations, lambda candidate: runner(candidate).case_id == case_id
                )
                save_case(out_dir, {
                    "seed": seed,
                    "iter": iteration,
                    "case_id": case_id,
                    "original_length": len(operations),
                    "operations": minimized,
                }, len(seen_cases) + 1)
                seen_cases.add(case_id)
            if iteration % LOG_INTERVAL == 0 or iteration == iters:
                write_progress(iteration)
    return len(seen_coverage), len(seen_cases)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iters", type=int, default=1000,
                        help="number of generated scenarios (default: 1000)")
    parser.add_argument("--seed", type=int, default=0,
                        help="reproducible generator seed (default: 0)")
    parser.add_argument("--log", type=Path, default=Path("artifacts/cov_log.csv"),
                        help="CSV output, replaced on each run")
    parser.add_argument("--out-dir", type=Path, default=Path("artifacts/cases"),
                        help="directory for minimized JSON cases")
    options = parser.parse_args()
    if options.iters < 0:
        parser.error("--iters must be non-negative")
    coverage, cases = run(options.iters, options.seed, options.log, options.out_dir)
    print(f"iterations={options.iters} coverage_labels={coverage} unique_cases={cases}")


if __name__ == "__main__":
    main()
