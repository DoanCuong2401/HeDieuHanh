"""Random syscall campaigns against real xv6 kernels in QEMU, with replay.

    python3 -m fuzzer.kernel_campaign run --kbug-mask 31 --out <new directory>
    python3 -m fuzzer.kernel_campaign run --kbug-mask 0 --out <new directory>
    python3 -m fuzzer.kernel_campaign evaluate --out <new directory>
    python3 -m fuzzer.kernel_campaign replay <run>/cases/KB1.json

Mask 0 is the unmodified-behaviour kernel/fuzzkernel (the control). Masks 1..31
select kernel/bugkernel-<mask>, which contains the planted defects described in
kernel_patches/kbugs.h. The generator knows nothing about the planted defects:
only panics and sanitizer warnings printed by the guest count as findings.

Each scenario boots a fresh guest. Scenarios are generated up front, so results
do not depend on --jobs. Findings are deduplicated by diagnostic, minimized with
fresh boots, replayed, run against the control kernel, and finally attributed by
replaying them on kernels that contain one planted defect each.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from time import monotonic

from .grammar import Operation, SyscallGrammar
from .minimizer import minimize_sequence
from .results import RunResult
from .xv6_runner import Xv6Runner

ROOT = Path(__file__).resolve().parents[1]
KBUGS = {
    "KB1": "use-after-free (write after kfree), kernel/pipe.c",
    "KB2": "heap buffer overflow, kernel/pipe.c",
    "KB3": "double free, kernel/pipe.c",
    "KB4": "integer overflow in read length, kernel/file.c + kernel/fs.c",
    "KB5": "page leak on error return, kernel/sysfile.c",
}
DEFECT_STATUSES = ("kernel_panic", "sanitizer_warning")


def drop_console_and_blocking(operations: Sequence[Operation]) -> list[Operation]:
    """Remove operations that are uninteresting by design, not by outcome.

    Dropped: console reads (wait for a human), console writes (the console is
    the result channel), reads that would wait forever on an empty pipe whose
    write end is open, and kill(1), which makes even stock xv6 panic with
    "init exiting". Oversized pipe writes stay in: they may hang until the
    timeout and are then reported as hang candidates, never as defects.
    """
    fds: dict[int, tuple] = {0: ("console",), 1: ("console",), 2: ("console",)}
    files = {"README"}
    kept: list[Operation] = []

    def free() -> list[int]:
        return [fd for fd in range(16) if fd not in fds]

    for operation in operations:
        name, args = operation["name"], operation["args"]
        if name == "kill" and args[0] == 1:
            continue
        if name == "open":
            path, flags = args
            if flags & 0x200:
                files.add(path)
            if path in files and free():
                fds[free()[0]] = ("file",)
        elif name == "pipe" and len(free()) >= 2:
            read_end, write_end = free()[:2]
            pipe = {"bytes": 0}
            fds[read_end], fds[write_end] = ("read", pipe), ("write", pipe)
        elif name == "close":
            fds.pop(args[0], None)
        elif name in ("read", "write") and args[0] in fds:
            kind = fds[args[0]]
            count = args[-1]
            if kind[0] == "console":
                continue
            if name == "read" and kind[0] == "read" and count > 0:
                pipe = kind[1]
                writer_open = any(k[0] == "write" and k[1] is pipe for k in fds.values())
                if pipe["bytes"] == 0 and writer_open:
                    continue
                pipe["bytes"] -= min(count, pipe["bytes"])
            elif name == "write" and kind[0] == "write" and count > 0:
                if any(k[0] == "read" and k[1] is kind[1] for k in fds.values()):
                    kind[1]["bytes"] += count
        kept.append(operation)
    return kept


def diagnostic(result: RunResult) -> str:
    """The guest lines that describe a finding, without addresses."""
    lines = re.findall(r"^(?:kcov_san: |ksan: |panic: )[^\r\n]*", result.stdout, re.MULTILINE)
    return " | ".join(re.sub(r"0x[0-9a-fA-F]+", "<addr>", line) for line in lines)


def _version(argv: list[str]) -> str:
    try:
        return subprocess.run(argv, cwd=ROOT, capture_output=True, text=True).stdout.splitlines()[0]
    except (OSError, IndexError):
        return "unknown"


def environment(runner: Xv6Runner) -> dict[str, str]:
    commit = _version(["git", "rev-parse", "HEAD"])
    return {
        "commit": commit if re.fullmatch(r"[0-9a-f]{40}", commit) else "not a git checkout",
        "kernel": runner.kernel,
        "kernel_sha256": hashlib.sha256((ROOT / runner.kernel).read_bytes()).hexdigest(),
        "qemu": _version(["qemu-system-riscv64", "--version"]),
    }


class Runners:
    """One lazily built runner per mask, with fresh guest state per call."""

    def __init__(self, timeout: float, build: bool = True):
        self.timeout, self.build = timeout, build
        self._runners: dict[int, Xv6Runner] = {}

    def __getitem__(self, mask: int) -> Xv6Runner:
        if mask not in self._runners:
            runner = Xv6Runner(timeout=self.timeout, build=self.build, kbug_mask=mask)
            runner.prepare()
            self._runners[mask] = runner
        return self._runners[mask]


def replay(record: dict, runners: Runners, repeats: int = 3) -> dict:
    """Rerun original and minimized inputs and the control; trust no flag."""
    if not isinstance(record, dict) or record.get("origin") != "qemu" or not record.get("case_id"):
        raise ValueError("expected a QEMU case record written by kernel_campaign")
    summary: dict = {"case_id": record["case_id"], "repeats": repeats}
    buggy = runners[record["config"]["kbug_mask"]]
    for name in ("original_operations", "operations"):
        results = [buggy(record[name]) for _ in range(repeats)]
        summary[name] = {
            "reproduced": sum(r.case_id == record["case_id"] for r in results),
            "diagnostics": sorted({diagnostic(r) for r in results}),
        }
    control = runners[0](record["operations"])
    summary["control_fuzzkernel"] = {"status": control.status, "case_id": control.case_id}
    summary["reproducible"] = all(summary[name]["reproduced"] == repeats
                                  for name in ("original_operations", "operations"))
    summary["absent_from_control"] = control.case_id != record["case_id"]
    return summary


def attribute(record: dict, runners: Runners) -> dict:
    """Map a finding to ground truth by rerunning it on other bugkernels.

    sufficient: defects that reproduce the finding on their own.
    necessary: defects without which the finding disappears. A defect can be
    necessary only as the witness, e.g. the kalloc() that notices KB1's damage,
    so only sufficient defects count as found.
    """
    def reproduces(mask: int) -> bool:
        return runners[mask](record["operations"]).case_id == record["case_id"]

    mask = record["config"]["kbug_mask"]
    present = [(1 << bit, name) for bit, name in enumerate(KBUGS) if mask >> bit & 1]
    return {"sufficient": [name for bit, name in present if reproduces(bit)],
            "necessary": [name for bit, name in present if not reproduces(mask & ~bit)]}


def campaign(out: Path, *, kbug_mask: int, iters: int, seed: int, length: int,
             timeout: float, jobs: int, build: bool = True) -> dict:
    if min(iters, length, jobs) < 1:
        raise ValueError("iters, length and jobs must be positive")
    out = Path(out)
    out.mkdir(parents=True)  # never merge with or overwrite an earlier run
    (out / "cases").mkdir()
    (out / "logs").mkdir()
    runners = Runners(timeout, build)
    runner = runners[kbug_mask]
    grammar = SyscallGrammar(seed=seed)
    scenarios = [drop_console_and_blocking(grammar.generate(length)) for _ in range(iters)]
    config = {"kbug_mask": kbug_mask, "iters": iters, "seed": seed, "length": length, "timeout": timeout}

    covered: set[str] = set()
    found: dict[str, tuple[int, RunResult]] = {}
    hangs: dict[str, int] = {}
    statuses: dict[str, int] = {}
    started = monotonic()
    with (out / "coverage.csv").open("w", newline="", encoding="utf-8") as coverage_stream, \
            (out / "iterations.csv").open("w", newline="", encoding="utf-8") as iteration_stream, \
            ThreadPoolExecutor(jobs) as pool:
        coverage_log, iteration_log = csv.writer(coverage_stream), csv.writer(iteration_stream)
        coverage_log.writerow(("iter", "elapsed_sec", "total_cov_edges", "unique_cases_found",
                               "origin", "coverage_kind", "seed"))
        iteration_log.writerow(("iter", "operations", "status", "case_id", "transitions",
                                "new_transitions", "dropped_pcs", "diagnostic"))
        for number, result in enumerate(pool.map(runner, scenarios), 1):
            statuses[result.status] = statuses.get(result.status, 0) + 1
            new = len(result.coverage - covered)
            covered |= result.coverage
            if result.status in DEFECT_STATUSES and result.case_id not in found:
                found[result.case_id] = (number, result)
                print(f"[iter {number}] NEW {result.status}: {diagnostic(result)}", flush=True)
            elif result.status == "timeout":
                hangs.setdefault(result.case_id, number)
            coverage_log.writerow((number, f"{monotonic() - started:.3f}", len(covered), len(found),
                                   result.origin, result.coverage_kind, seed))
            iteration_log.writerow((number, len(scenarios[number - 1]), result.status, result.case_id or "",
                                    len(result.coverage), new, sum(t.dropped for t in result.traces),
                                    diagnostic(result)))
    elapsed = monotonic() - started
    env = environment(runner)

    cases = []
    for case_id, (number, result) in found.items():
        original = scenarios[number - 1]
        known: dict[str, bool] = {}

        def same_failure(candidate: list[Operation]) -> bool:
            key = json.dumps(candidate)
            if key not in known:
                known[key] = runner(candidate).case_id == case_id
            return known[key]

        minimized = minimize_sequence(original, same_failure)
        record = {
            "origin": "qemu", "coverage_kind": result.coverage_kind, "case_id": case_id,
            "status": result.status, "diagnostic": diagnostic(result), "iter": number,
            "config": config, "environment": env,
            "original_length": len(original), "minimized_length": len(minimized),
            "minimizer_boots": len(known),
            "original_operations": original, "operations": minimized,
        }
        record["replay"] = replay(record, runners)
        record["attribution"] = attribute(record, runners)
        record["planted_defects"] = record["attribution"]["sufficient"]
        joint = "+".join(record["attribution"]["necessary"])
        name = "+".join(record["planted_defects"]) or (f"joint-{joint}" if joint else "unattributed")
        path = out / "cases" / f"{name}.json"
        if path.exists():
            path = out / "cases" / f"{name}-{case_id[-8:]}.json"
        path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        (out / "logs" / f"{path.stem}.original.log").write_text(result.stdout, encoding="utf-8")
        (out / "logs" / f"{path.stem}.minimized.log").write_text(runner(minimized).stdout, encoding="utf-8")
        cases.append(record)
        print(f"[case] {name}: {len(original)} -> {len(minimized)} operations, "
              f"reproducible={record['replay']['reproducible']}, "
              f"absent_from_control={record['replay']['absent_from_control']}", flush=True)

    summary = {
        "origin": "qemu", "config": config, "environment": env, "jobs": jobs,
        "fuzzing_seconds": round(elapsed, 1), "statuses": statuses,
        "coverage_kind": "selected_hook_transitions", "total_transitions": len(covered),
        "hang_candidates": len(hangs),
        "unique_defects": [{key: record[key] for key in (
            "planted_defects", "attribution", "status", "diagnostic", "iter", "original_length", "minimized_length")}
            | {"reproducible": record["replay"]["reproducible"],
               "absent_from_control": record["replay"]["absent_from_control"]} for record in cases],
        "planted_defects_found": sorted({name for record in cases for name in record["planted_defects"]}),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def evaluate(out: Path, **options) -> dict:
    """Same generated inputs on the control, each single defect, then all five.

    Single-defect runs show that each defect is found by itself; in the combined
    kernel an early panic or a shared diagnostic can hide another defect.
    """
    out = Path(out)
    out.mkdir(parents=True)
    runs = {"control": 0, **{name: 1 << bit for bit, name in enumerate(KBUGS)}, "all": 31}
    summaries = {}
    for name, mask in runs.items():
        print(f"== {name} (mask {mask})", flush=True)
        summaries[name] = campaign(out / name, kbug_mask=mask, **options)
    rows = ["| ID | Defect | Guest diagnostic | Found at iteration | Operations | Replay | On control kernel |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
    found = []
    for name, description in KBUGS.items():
        case = next((c for c in summaries[name]["unique_defects"] if name in c["planted_defects"]), None)
        if case is None:
            rows.append(f"| {name} | {description} | NOT FOUND | - | - | - | - |")
            continue
        if case["reproducible"] and case["absent_from_control"]:
            found.append(name)
        message = case["diagnostic"].rsplit(" | ", 1)[-1]
        rows.append(f"| {name} | {description} | `{message}` | {case['iter']} | "
                    f"{case['original_length']} -> {case['minimized_length']} | "
                    f"{'3/3' if case['reproducible'] else 'UNSTABLE'} | "
                    f"{'absent' if case['absent_from_control'] else 'PRESENT'} |")
    (out / "defects.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
    result = {"found_in_isolation": found, "found_in_combined_kernel": summaries["all"]["planted_defects_found"],
              "control_defects": len(summaries["control"]["unique_defects"]),
              "control_transitions": summaries["control"]["total_transitions"], "options": options}
    result["pass"] = len(found) == len(KBUGS) and result["control_defects"] == 0
    (out / "evaluation.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("\n".join(rows))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="fuzz one kernel")
    run.add_argument("--kbug-mask", type=int, default=0, help="0: control kernel; 31: all five defects")
    every = commands.add_parser("evaluate", help="control, each defect alone, all defects")
    for command in (run, every):
        command.add_argument("--iters", type=int, default=150)
        command.add_argument("--seed", type=int, default=26134)
        command.add_argument("--length", type=int, default=24, help="operations generated per scenario")
        command.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
        command.add_argument("--out", type=Path, required=True, help="new output directory")
    run.add_argument("--expect", type=int, help="exit 1 unless exactly this many planted defects "
                     "were found, every finding replays and none appears on the control")
    again = commands.add_parser("replay", help="replay a saved case on the buggy and control kernels")
    again.add_argument("case", type=Path)
    again.add_argument("--repeats", type=int, default=3)
    for command in (run, every, again):
        command.add_argument("--timeout", type=float, default=5.0, help="seconds per guest boot")
    options = parser.parse_args()
    try:
        if options.command == "replay":
            record = json.loads(options.case.read_text(encoding="utf-8"))
            summary = replay(record, Runners(options.timeout), options.repeats)
            print(json.dumps(summary, indent=2))
            raise SystemExit(0 if summary["reproducible"] and summary["absent_from_control"] else 1)
        common = {name: getattr(options, name) for name in ("iters", "seed", "length", "timeout", "jobs")}
        if options.command == "evaluate":
            result = evaluate(options.out, **common)
            print(json.dumps(result, indent=2))
            raise SystemExit(0 if result["pass"] else 1)
        summary = campaign(options.out, kbug_mask=options.kbug_mask, **common)
    except (ValueError, KeyError, OSError, RuntimeError) as error:
        parser.exit(2, f"kernel campaign failed: {error}\n")
    print(json.dumps(summary, indent=2))
    if options.expect is not None:
        ok = len(summary["planted_defects_found"]) == options.expect and all(
            case["reproducible"] and case["absent_from_control"] for case in summary["unique_defects"])
        # On the control kernel any defect at all is unexpected.
        if options.expect == 0:
            ok = ok and not summary["unique_defects"]
        raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
