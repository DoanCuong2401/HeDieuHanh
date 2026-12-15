"""Seeded scenarios with explicit simulation (default) or opt-in QEMU backend.

Run with ``python3 fuzzer/fuzzer.py --iters 1000 --seed 0`` or as a module.
Each run starts fresh without loading old logs or cases. The CSV is replaced;
existing JSON cases are preserved by exclusive creation of new filenames.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Callable, Sequence
from pathlib import Path
from time import monotonic

if __package__:
    from .grammar import MAX_OPERATIONS, Operation, SyscallGrammar
    from .minimizer import minimize_sequence
    from .qemu_runner import positive_timeout
    from .results import RunResult
else:
    from grammar import MAX_OPERATIONS, Operation, SyscallGrammar
    from minimizer import minimize_sequence
    from qemu_runner import positive_timeout
    from results import RunResult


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
    *,
    length: int = 32,
    origin: str | None = None,
) -> tuple[int, int]:
    """Return (coverage labels, unique outcomes) for this run only.

    Only generated scenarios contribute coverage; minimizer probes do not.
    Unique cases are counted by runner outcome ID, not by input sequence.
    """
    if type(iters) is not int or iters < 0:
        raise ValueError("iters must be a non-negative integer")
    if not callable(runner):
        raise ValueError("runner must be callable")
    grammar = SyscallGrammar(seed=seed)
    if type(length) is not int or not 0 <= length <= MAX_OPERATIONS:
        raise ValueError(f"length must be an integer within [0, {MAX_OPERATIONS}]")
    origin = origin if origin is not None else getattr(runner, "origin", "simulation")
    kinds = {"simulation": "synthetic_labels", "qemu": "selected_hook_transitions"}
    if not isinstance(origin, str) or origin not in kinds:
        raise ValueError("origin must be simulation or qemu")
    try:
        log, out_dir = Path(log), Path(out_dir)
    except TypeError as error:
        raise ValueError("log and out_dir must be paths") from error
    if log.resolve() == out_dir.resolve():
        raise ValueError("log and out_dir must be different paths")

    def observe(operations: Sequence[Operation]) -> RunResult:
        result = runner(operations)
        if not isinstance(result, RunResult):
            raise TypeError("runner must return the shared RunResult interface")
        if result.origin != origin or result.coverage_kind != kinds[origin]:
            raise ValueError("runner provenance changed or does not match campaign backend")
        if not isinstance(result.coverage, frozenset) or any(
            not isinstance(label, str) for label in result.coverage
        ) or (result.case_id is not None and
              (not isinstance(result.case_id, str) or not result.case_id)):
            raise ValueError("invalid runner coverage or failure identity")
        return result
    seen_coverage: set[str] = set()
    seen_cases: set[str] = set()
    log.parent.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    started = monotonic()

    with log.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("iter", "elapsed_sec", "total_cov_edges", "unique_cases_found",
                         "origin", "coverage_kind"))

        def write_progress(iteration: int) -> None:
            writer.writerow((iteration, f"{monotonic() - started:.6f}",
                             len(seen_coverage), len(seen_cases), origin, kinds[origin]))
            stream.flush()

        write_progress(0)
        for iteration in range(1, iters + 1):
            operations = grammar.generate(length=length)
            result = observe(operations)
            seen_coverage.update(result.coverage)
            case_id = result.case_id
            if case_id is not None and case_id not in seen_cases:
                # Preserve the SAME outcome, not merely any special branch.
                minimized = minimize_sequence(
                    operations, lambda candidate: observe(candidate).case_id == case_id
                )
                save_case(out_dir, {
                    "seed": seed,
                    "iter": iteration,
                    "case_id": case_id,
                    "original_length": len(operations),
                    "operations": minimized,
                    "origin": origin,
                    "coverage_kind": kinds[origin],
                    "status": result.status,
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
    parser.add_argument("--backend", choices=("simulation", "qemu"), default="simulation")
    parser.add_argument("--length", type=int, default=32)
    parser.add_argument("--timeout", type=float, default=5.0, help="QEMU run deadline in seconds")
    parser.add_argument("--log", type=Path, default=Path("artifacts/coverage/simulation/cov_log.csv"),
                        help="CSV output, replaced on each run")
    parser.add_argument("--out-dir", type=Path, default=Path("artifacts/reproducers/simulation"),
                        help="directory for minimized JSON cases")
    options = parser.parse_args()
    try:
        positive_timeout(options.timeout)
        runner = simulate
        if options.backend == "qemu":
            if __package__:
                from .xv6_runner import Xv6Runner
            else:
                from xv6_runner import Xv6Runner
            runner = Xv6Runner(timeout=options.timeout)
        coverage, cases = run(options.iters, options.seed, options.log, options.out_dir,
                              runner, length=options.length, origin=options.backend)
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(2, f"campaign failed: {error}\n")
    metric = "synthetic_labels" if options.backend == "simulation" else "selected_hook_transitions"
    print(f"origin={options.backend} iterations={options.iters} {metric}={coverage} unique_cases={cases}")


if __name__ == "__main__":
    main()
