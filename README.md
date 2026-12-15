# xv6-RISC-V educational reliability testing

## Overview and objectives

This project extends the existing xv6 checkout with a reproducible syscall
scenario generator, isolated QEMU execution, bounded selected-hook coverage,
allocator poison checking, opt-in resource accounting, sequence minimization,
host-only educational fixtures, verified replay and provenance-aware plots.

The fuzzer finds five defects planted in real syscall paths of a separate xv6
kernel, minimizes each one and replays it in QEMU; see
[Fuzzing a kernel with planted defects](#fuzzing-a-kernel-with-planted-defects).
These are planted, known defects, not previously unknown xv6 vulnerabilities.
The host-only fixtures EDU001-EDU005 are a separate, simulated demonstration.

The normal kernel has no compiler coverage export. Measured tracing covers only
selected syscall implementation files, not the full kernel. Scope and open points
per requirement are in the [requirement matrix](artifacts/reports/requirement_matrix.md).

The original upstream [README](README) and [LICENSE](LICENSE) are preserved.

## Assignment interpretation and safe alternatives

The R01–R11 mapping follows the labels supplied in the project conversation;
the original assignment handout was not supplied. Mandatory requirements are
R01–R06 and R09–R11; R07–R08 are stretch requirements. Do not interpret successful
host mocks or ordinary guest tests as satisfying unverified live-kernel claims.

| Intended objective | Implemented scope | Difference / acceptance consequence |
| --- | --- | --- |
| Generate and execute syscall scenarios | Seeded grammar, binary protocol, fresh QEMU images | FD model assumes successful acquisition; raw arguments can fail or block |
| Collect kernel coverage | Actual compiler return-PC hooks in two syscall files | 256-PC prefixes, not full-kernel CFG coverage |
| Detect memory/resource defects | Poison-on-free/check-on-reuse; opt-in accounting | Not general ASan, double-free detection or ownership-based leak proof |
| Demonstrate five faults | Five planted defects (KB1-KB5) in `kernel/bugkernel-<mask>`, found through ordinary syscalls; plus five host-only mock fixtures | Planted, not unknown, defects; off in every other kernel |
| Minimize and replay failures | Kernel failures reduced to 1-6 syscalls and replayed in fresh guests; also fixture sequences | Deletion only: arguments are not shrunk, no global-minimum proof |
| Show a live demonstration and coverage growth | Live random campaign on the defective kernel, measured coverage per scenario, ordinary QEMU workloads | Random generation, not coverage-guided mutation |

## Architecture and repository layout

- [fuzzer/grammar.py](fuzzer/grammar.py): seeded grammar, bounded scenarios,
  descriptor lifecycle checks and canonical JSON serialization.
- [fuzzer/fuzzer.py](fuzzer/fuzzer.py), [results.py](fuzzer/results.py): explicit
  simulation/QEMU backends, shared result interface and provenance metadata.
- [qemu_runner.py](fuzzer/qemu_runner.py), [xv6_runner.py](fuzzer/xv6_runner.py),
  [fuzzexec.c](user/fuzzexec.c): snapshot processes, private images, validated
  binary scenarios, real guest results and explicit KCOV records.
- [kernel_patches/](kernel_patches/): bounded PC tracing, poison checking,
  resource-accounting scopes, and disabled-by-default legacy kernel fixtures.
- [minimizer.py](fuzzer/minimizer.py): deterministic deletion reduction with
  optional validity and failure-identity guards.
- [educational_fixtures.py](fuzzer/educational_fixtures.py),
  [fixture_minimization.py](fuzzer/fixture_minimization.py): safe host-only checks
  and original/reduced/replay evidence.
- [scripts/](scripts/): demonstration, verified replay, C harness runner and plots.
- [tests/](tests/): Python unit/protocol/orchestration tests and isolated C harnesses.
- [artifacts/](artifacts/): actual evidence organized as below. Mock test outputs
  remain in temporary directories, not presented as measured experiments.

```text
artifacts/
  logs/          final checks, build and genuine console logs
  coverage/      measured CSV/PNG/raw PC observations; separate legacy simulation
  fixtures/      explicitly synthetic host diagnostic results
  reproducers/   original/reduced educational records; legacy simulation cases
  replay/        fresh fixture identity/diagnostic verification
  reports/       requirement matrix, test summary, final report and limitations
```

Demo run IDs are shared across all six categories. The summary under
`artifacts/reports/<run>/summary.json` maps each category. Prior evidence was
relocated without changing file bytes; the [migration manifest](artifacts/reports/artifact_migration.json)
records original/new paths and SHA-256 values.

## Prerequisites and setup

- Python 3.10+, pytest, host GCC with UBSan and POSIX threads.
- A RISC-V GCC/binutils toolchain supported by the existing Makefile.
- QEMU RISC-V system emulator, `make`, `bc`, Perl and standard POSIX tools.
- NumPy/Matplotlib for plotting; Agg is selected before pyplot for headless use.

Use the existing environment if available. An optional fresh setup is:

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r scripts/requirements-dev.txt
```

No automatic installation or network access is performed by the demo. The
checked environment and actual dependency versions are recorded in
[environment_and_host_checks.json](artifacts/reports/environment_and_host_checks.json).
Set `TMPDIR`/`MPLCONFIGDIR` to writable scratch/cache locations if necessary.

## Build and ordinary xv6 regression

```sh
make -B kernel_patches/planted_bugs.o PLANTED_BUG_MASK=0
make -j"$(nproc)" kernel/kernel fs.img fuzz-build PLANTED_BUG_MASK=0
```

This is an incremental build; it does not clean or reconstruct the repository.
The targeted forced object rebuild clears stale normal fixture settings. The
fuzz kernel uses a separate object forced to mask zero. Changing a make variable
alone does not invalidate an existing normal object. The existing VS Code build
task performs these checks. The normal kernel and separate fuzz kernel are not
interchangeable; only the latter exposes the tracing-control syscall.

## Demonstration

```sh
. .venv/bin/activate
python3 scripts/demo_reliability.py --run
```

The explicitly opted-in workflow builds with faults disabled, boots a three-hart
normal kernel and runs `ls`, `echo hello`, `forktest`, `usertests -q`. Snapshot
writes preserve the normal disk. Separate single-hart workloads collect actual
selected-hook PC transitions, followed by isolated host fixtures and verified
replay. The script prints observations and a summary; any failed stage returns
nonzero. `--skip-build` requires prepared mask-zero binaries. `--skip-measured`
means coverage is not run, not that zero coverage was measured.

See [scripts/DEMO.md](scripts/DEMO.md) for deadlines, evidence, plot semantics and
the explicit differences from fuzzing a live buggy branch.

## Fuzzing a kernel with planted defects

```sh
# About one minute of fuzzing, then minimization, replay and attribution:
python3 -m fuzzer.kernel_campaign run --kbug-mask 31 --out /tmp/live
# Same inputs on the control kernel, each defect alone, and all five together:
python3 -m fuzzer.kernel_campaign evaluate --out /tmp/evaluation
# Replay a saved reproducer three times, then once on the control kernel:
python3 -m fuzzer.kernel_campaign replay artifacts/evaluation/seed26134/KB1/cases/KB1.json
```

| ID | Planted defect | Detected by |
| --- | --- | --- |
| KB1 | Use-after-free: pipe field written after `kfree` | Page poison check at the next `kalloc` |
| KB2 | Heap overflow: bulk pipe write not clamped to 512 bytes | Redzone check at `kfree` |
| KB3 | Double free: pipe closed with unread data | Page state check at `kfree` |
| KB4 | Integer overflow: negative `read` length accepted | Existing xv6 assertion `log_write outside of trans` |
| KB5 | Page leak: missing `kfree` when `open` fails | Free-page count before and after the scenario |

The defects live behind `KBUG(n)` in [kbugs.h](kernel_patches/kbugs.h).
`make bug-build KBUG_MASK=31` writes `kernel/bugkernel-31`; the mask is part of all
file names, and in `kernel/kernel` and `kernel/fuzzkernel` the code compiles to
nothing. The redzone, double-free and leak checks are in
[ksan_shadow.c](kernel_patches/ksan_shadow.c) and also run in the control kernel,
which shows that they do not fire on correct code. The generator has no knowledge
of the defects. Results: [evaluation](artifacts/evaluation/seed26134/defects.md).

## Simulation versus real QEMU campaigns

```sh
python3 -m fuzzer.fuzzer --backend simulation --iters 100 --seed 42
python3 -m fuzzer.fuzzer --backend qemu --iters 1 --length 0 --timeout 30 --log artifacts/coverage/qemu_boot.csv --out-dir artifacts/reproducers/qemu_boot
```

Simulation is the default. Its labels and two artificial outcomes are not kernel
edges or bugs. The second command is an empty boot/executor check, not meaningful
syscall coverage. Random nonempty guest scenarios can legitimately block and
time out; a timeout candidate is not proof of a kernel defect. Every invocation,
including minimizer probes, starts fresh guest state. Campaign CSVs and cases
include `origin` and `coverage_kind`; mixed sources are rejected.

## Educational fixtures, minimization and replay

| ID | Safe host-only concept |
| --- | --- |
| EDU001 | Poison-pattern mismatch in owned mock bytes |
| EDU002 | Bounds rejection before any invalid buffer access |
| EDU003 | Duplicate-release bookkeeping rejection, no duplicate OS free |
| EDU004 | Checked arithmetic bound before multiplication/allocation |
| EDU005 | Integer resource-accounting imbalance, no actual leak |

```sh
python3 -m fuzzer.educational_fixtures --run-all
python3 -m fuzzer.fixture_minimization --generate-all
bash scripts/replay_bug.sh artifacts/reproducers/educational/EDU001.json
```

Each fixture has an independent deterministic test and canonical expected
diagnostic. Seven-step sequences contain no-op noise and a different fixture as
a decoy; each reduces to one atomic target invocation. Records contain both
sequences, lengths, exact diagnostics and three original/reduced observations.
Replay reruns checks rather than trusting saved PASS flags, and rejects tampered
IDs, diagnostics, lengths or evidence. Legacy simulator cases are distinct;
QEMU records are not replayed as host fixtures. These commands never enable
guest fault fixtures or reproduce actual kernel vulnerabilities.

## Coverage plots

```sh
python3 scripts/plot_coverage.py --input artifacts/coverage/<run>/measured_coverage.csv --output artifacts/coverage/<run>/measured_coverage.png
```

The plotter validates columns, numeric bounds, row widths, increasing workload/
iteration indices and nondecreasing cumulative counts. It does not repair or
invent data. Simulation, actual selected-hook observations, and legacy data of
unverified provenance receive different titles/labels. Metadata is not proof by
itself: retain raw KCOV evidence. Only actual measured transition sets feed demo
graphs; synthetic fixture counts do not. No full-kernel coverage percentage is
claimed. Existing simulation artifacts are preserved in their own directory.

## Tests and acceptance

```sh
python3 -m pip check
python3 -m pytest tests/ -v
python3 scripts/check_kernel_hooks.py
git diff --check
```

The C runner compiles temporary host binaries with warnings-as-errors and UBSan,
then removes them. Enabled legacy fixture tests use a simulated allocator and
caught host panics, never guest fault injection. Python runner/demo unit tests
mock QEMU; only saved actual QEMU runs establish guest observations.

See the [test summary](artifacts/reports/test_summary.md),
[acceptance matrix](artifacts/reports/requirement_matrix.md),
[final report](artifacts/reports/final_report.md), and
[known limitations](artifacts/reports/known_limitations.md). CI runs the upstream
checks and, in the `fuzzer` job, the Python and C tests, the demo, the evaluation
and a replay; its logs are kept as the `fuzzer-evidence` artifact.

## Delivery hygiene, remaining work and license

No commits, pushes or merges are performed. Virtual environments, caches,
temporary binaries and common credential-file patterns are ignored; they are
not deliverables. The pre-existing tracked `kernel/fuzzkernel` changes when built:
ignore rules do not untrack it. It remains unstaged/uncommitted and needs an
explicit reviewed tracking cleanup before any future commit. Do not blindly
stage generated files. Preserve intentional logs/reports/coverage evidence, not
temporary build products. Coverage-guided mutation, tracing beyond two kernel
files and ownership-aware leak detection remain separate work.

This is based on MIT xv6-RISC-V. Keep the upstream attribution in [README](README)
and the existing terms in [LICENSE](LICENSE).
