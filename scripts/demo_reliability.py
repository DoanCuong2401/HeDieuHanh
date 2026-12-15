"""Explicit local reliability demo, not a live-bug fuzzing campaign.

Run from any directory with the project venv Python and --run. Ordinary QEMU
workloads use snapshot writes. Measured selected-hook data and host-only
fixtures are separate phases. No network, guest fault trigger or git operation.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import monotonic

# Direct script invocation works independently of the caller's cwd.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fuzzer.educational_fixtures import FIXTURE_IDS, run_fixture
from fuzzer.fixture_minimization import replay_record, save_records
from fuzzer.qemu_runner import positive_timeout, run_qemu
from fuzzer.xv6_runner import Xv6Runner
from scripts.plot_coverage import plot_coverage


NORMAL_COMMANDS = ("ls", "echo hello", "forktest", "usertests -q")
MEASURED_WORKLOADS = (
    ("read_readme", [
        {"name": "open", "args": ["README", 0]},
        {"name": "read", "args": [3, 16]},
        {"name": "close", "args": [3]},
    ]),
    ("pipe_zero_read", [
        {"name": "pipe", "args": []},
        {"name": "read", "args": [3, 0]},
        {"name": "close", "args": [3]},
        {"name": "close", "args": [4]},
    ]),
    ("fork_sbrk_zero", [
        {"name": "fork", "args": []},
        {"name": "sbrk", "args": [0]},
    ]),
)


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_demo(output_parent: Path, *, build: bool = True, measure: bool = True,
             normal_timeout: float = 300, coverage_timeout: float = 30) -> tuple[Path, dict]:
    normal_timeout = positive_timeout(normal_timeout, "normal_timeout")
    coverage_timeout = positive_timeout(coverage_timeout, "coverage_timeout")
    if type(build) is not bool or type(measure) is not bool:
        raise ValueError("build and measure must be bool")
    output_parent = Path(output_parent)
    output_parent.mkdir(parents=True, exist_ok=True)
    output_parent = output_parent.resolve()
    categories = ("logs", "coverage", "fixtures", "reproducers", "replay", "reports")
    for category in categories:
        (output_parent / category).mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="demo_", dir=output_parent / "reports"))
    paths = {"reports": output}
    for category in categories[:-1]:
        paths[category] = output_parent / category / output.name
        paths[category].mkdir()
    relative_paths = {name: str(path.relative_to(output_parent)) for name, path in paths.items()}
    summary = {"status": "RUNNING", "scope": "local reliability demonstration, not live-bug fuzzing",
               "guest_fault_injection": "disabled", "kernel_vulnerabilities_discovered": None,
               "normal": None, "measured": {"status": "NOT_RUN"}, "synthetic_fixtures": [],
               "paths": relative_paths}
    disk_hash = None
    stage = "build"
    try:
        if build:
            with (paths["logs"] / "build.log").open("w", encoding="utf-8") as log:
                # A targeted object rebuild clears any stale enabled normal
                # fixture object. No clean, reset or destructive Git command.
                subprocess.run(["make", "-B", "kernel_patches/planted_bugs.o", "PLANTED_BUG_MASK=0"],
                               cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, timeout=180, check=True)
                targets = ["kernel/kernel", "fs.img"] + (["fuzz-build"] if measure else [])
                subprocess.run(["make", "-j", str(os.cpu_count() or 1), *targets, "PLANTED_BUG_MASK=0"], cwd=ROOT,
                               stdout=log, stderr=subprocess.STDOUT, timeout=180, check=True)
        summary["build_mode"] = "built with faults disabled" if build else "prebuilt; caller must prepare mask-zero builds"
        summary["normal_kernel_sha256"] = _hash(ROOT / "kernel/kernel")
        disk_hash = _hash(ROOT / "fs.img")
        stage = "normal workloads"
        print("[normal] QEMU snapshot, 3 harts: ls; echo hello; forktest; usertests -q", flush=True)
        normal = run_qemu(NORMAL_COMMANDS, cwd=ROOT, timeout=normal_timeout, cpus=3)
        (paths["logs"] / "normal_console.log").write_text(normal.stdout, encoding="utf-8")
        text = normal.stdout.replace("\r", "")
        checks = {
            "ls_readme_observed": bool(re.search(r"^README\s+2\s+\d+\s+\d+\s*$", text, re.MULTILINE)),
            "echo_hello_observed": bool(re.search(r"^hello$", text, re.MULTILINE)),
            "forktest_ok_observed": "fork test OK" in text,
            "usertests_pass_observed": "ALL TESTS PASSED" in text,
        }
        normal_ok = (normal.exit_code == 0 and not normal.timed_out and all(checks.values())
                     and "panic:" not in text and "KCOV_" not in text)
        summary["normal"] = {"origin": "qemu_console", "status": "PASS" if normal_ok else "FAIL",
                             "qemu_exit": normal.exit_code, "timed_out": normal.timed_out,
                             "checks": checks, "coverage": None,
                             "coverage_note": "Normal kernel has no compiler coverage export; trap PCs are diagnostics only."}
        print(normal.stdout, flush=True)
        if not normal_ok:
            raise RuntimeError("normal workload checks failed; inspect normal_console.log")

        if measure:
            stage = "selected-hook measurements"
            summary["measured_kernel_sha256"] = _hash(ROOT / "kernel/fuzzkernel")
            runner = Xv6Runner(root=ROOT, build=False, timeout=coverage_timeout,
                               runs_dir=paths["coverage"] / "raw_observations")
            seen, measurements = set(), []
            started = monotonic()
            csv_path = paths["coverage"] / "measured_coverage.csv"
            with csv_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(("workload_index", "workload", "elapsed_sec", "total_cov_edges", "origin", "coverage_kind"))
                for index, (name, operations) in enumerate(MEASURED_WORKLOADS, 1):
                    result = runner(operations)
                    (paths["logs"] / f"measured_{name}.log").write_text(result.stdout, encoding="utf-8")
                    if result.origin != "qemu" or result.coverage_kind != "selected_hook_transitions":
                        raise RuntimeError("measurement returned non-QEMU provenance")
                    if result.status != "completed" or result.exit_code != 0 or result.guest_exit != 0 or result.timed_out:
                        raise RuntimeError(f"measured workload {name} did not complete successfully")
                    if not result.pcs or len(result.traces) != len(operations) or not all(t.complete for t in result.traces):
                        raise RuntimeError(f"measured workload {name} lacks complete explicit KCOV observations")
                    returns = [value for _, value in result.returns]
                    expected = {"read_readme": [3, 16, 0], "pipe_zero_read": [0, 0, 0, 0]}
                    if name in expected and returns != expected[name]:
                        raise RuntimeError(f"unexpected ordinary syscall results for {name}: {returns}")
                    if name == "fork_sbrk_zero" and not (returns[0] > 0 and returns[1] > 0):
                        raise RuntimeError("fork/sbrk(0) did not return successful results")
                    seen.update(result.coverage)
                    measurement = {"workload_index": index, "workload": name, "returns": result.returns,
                                   "retained_pcs": len(result.pcs), "observed_transitions": len(result.coverage),
                                   "cumulative_transitions": len(seen), "dropped": sum(t.dropped for t in result.traces),
                                   "sample_observed_pcs": [hex(pc) for pc in result.pcs[:8]]}
                    measurements.append(measurement)
                    writer.writerow((index, name, f"{monotonic() - started:.6f}", len(seen), result.origin, result.coverage_kind))
                    stream.flush()
                    print("[measured selected hooks] " + json.dumps(measurement), flush=True)
            plot_coverage(csv_path, paths["coverage"] / "measured_coverage.png")
            summary["measured"] = {"status": "PASS", "origin": "qemu", "coverage_kind": "selected_hook_transitions",
                                   "instrumented_files": ["kernel/sysproc.c", "kernel/sysfile.c"],
                                   "full_kernel_coverage": False, "cumulative_transitions": len(seen),
                                   "workloads": measurements}

        stage = "isolated host fixtures"
        records = save_records(paths["reproducers"], enabled=True)
        for fixture_id, path in zip(FIXTURE_IDS, records):
            fixture = run_fixture(fixture_id, enabled=True)
            verification = replay_record(json.loads(path.read_text(encoding="utf-8")), enabled=True)
            if not fixture.detected or verification["fixture_id"] != fixture_id:
                raise RuntimeError("synthetic fixture did not verify")
            _write_json(paths["fixtures"] / f"{fixture_id}.json", asdict(fixture))
            _write_json(paths["replay"] / f"{fixture_id}.json", verification)
            summary["synthetic_fixtures"].append({**asdict(fixture), "replay": verification})
            print(f"[synthetic fixture, NOT a kernel vulnerability] {fixture.diagnostic}", flush=True)
        summary["status"] = "PASS"
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        summary["status"] = "FAIL"
        summary["failed_stage"] = stage
        summary["error"] = str(error)
    finally:
        if disk_hash is not None:
            try:
                summary["normal_disk_unchanged"] = disk_hash == _hash(ROOT / "fs.img")
                if not summary["normal_disk_unchanged"]:
                    summary["status"] = "FAIL"
                    summary["error"] = "normal disk image changed during snapshot demonstration"
            except OSError as error:
                summary["status"], summary["error"] = "FAIL", str(error)
        _write_json(output / "summary.json", summary)
    print(f"[summary] status={summary['status']} output={output}", flush=True)
    print("Synthetic fixture detection/replay is NOT actual kernel vulnerability discovery or reproduction.", flush=True)
    return output, summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="explicitly start the local demonstration")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts")
    parser.add_argument("--skip-build", action="store_true", help="use current, prepared mask-zero binaries")
    parser.add_argument("--skip-measured", action="store_true", help="do not claim or plot unavailable compiler coverage")
    parser.add_argument("--normal-timeout", type=float, default=300)
    parser.add_argument("--coverage-timeout", type=float, default=30)
    options = parser.parse_args()
    if not options.run:
        parser.error("demo disabled; --run is required")
    try:
        _, summary = run_demo(options.output_dir, build=not options.skip_build, measure=not options.skip_measured,
                              normal_timeout=options.normal_timeout, coverage_timeout=options.coverage_timeout)
    except (OSError, ValueError) as error:
        parser.exit(2, f"demo configuration failed: {error}\n")
    if summary["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
