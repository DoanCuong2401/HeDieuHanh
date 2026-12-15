# Demonstrations

## Live fuzzing of the defective kernel (about 5 minutes)

```sh
. .venv/bin/activate
make fuzz-build && make bug-build KBUG_MASK=31      # once, before the demo
python3 -m fuzzer.kernel_campaign run --kbug-mask 31 --iters 60 --out /tmp/live
python3 -m fuzzer.kernel_campaign replay artifacts/evaluation/seed26134/KB3/cases/KB3.json
python3 scripts/plot_coverage.py --input /tmp/live/coverage.csv --output /tmp/live/coverage.png
```

1. `[iter N] NEW ...` lines appear while random syscall scenarios run, one fresh
   guest each. With the default seed, 60 scenarios reach KB1, KB2, KB3 and KB5;
   KB4 needs the default 150.
2. `[case] ...` lines show each failing scenario being reduced and attributed.
   This takes longer than the fuzzing because every candidate is a guest boot.
   To save time, stop here with Ctrl-C and replay a saved case.
3. Replay prints `reproduced: 3` for the original and the minimized input, and
   the result of the same input on the control kernel.

Show `logs/*.minimized.log` in the output directory for the real guest console.
Output directories must not exist yet. Everything below is the other, older demo:
it does not involve the defective kernel.

# Safe local xv6 reliability demonstration

This workflow runs fixed, ordinary workloads on the current checkout. It is
**not fuzzing a live buggy branch**, not a vulnerability search, and not an
exploit demonstration. It does not switch branches, download code, clean/reset
the repository, commit, push, or enable guest fault fixtures.

## Run

Use Python 3.10+ with the existing project environment, Matplotlib, a working
RISC-V toolchain and QEMU. The plot dependencies are listed in
[requirements-plot.txt](./requirements-plot.txt); no automatic installation runs.
From the repository root:

```sh
if [ -f .venv/bin/activate ]; then . .venv/bin/activate; fi
python3 scripts/demo_reliability.py --run
```

`--run` is required: importing the script or omitting that flag starts no demo.
The default build is incremental, explicitly requests `PLANTED_BUG_MASK=0`, and
forces only the normal fixture object to clear stale enabled build settings.
The instrumented kernel already uses its own forced-disabled fixture object.
No clean build or guest fixture trigger is performed.

After running the existing "Validate xv6 kernel hooks (faults disabled)" build
task, `--skip-build` uses those prepared mask-zero binaries. Do not use that
option with arbitrary stale/pre-enabled binaries. `--skip-measured` runs the
normal workload and host fixtures without claiming or plotting unavailable
compiler coverage. Deadlines can be configured using `--normal-timeout` (300
seconds by default) and `--coverage-timeout` (30 seconds per measured workload).
`TMPDIR` and `MPLCONFIGDIR` may select writable scratch/cache directories in
restricted environments; no display is needed because the plotter uses Agg.

## Three separate phases

1. **Ordinary xv6 observations:** a fresh normal-kernel QEMU process, three
   harts, runs `ls`, `echo hello`, `forktest`, and `usertests -q`. The real console
   log is saved and displayed. Expected output markers, timeout, QEMU exit and
   absence of kernel panic are checked. QEMU exit is not a guest-command exit
   code. Protection tests can print trap diagnostics before reporting `OK`.
   The normal kernel has no compiler coverage export: summary coverage is
   `null`/unavailable, **not an invented zero or inferred count of trap PCs**.
2. **Measured selected-hook observations:** separate single-hart, private-image
   runs execute read-README, pipe/zero-length-read/close, and fork/`sbrk(0)`
   scenarios. All are fixed, ordinary workloads. Genuine `KCOV_*` PCs, return
   values, drop counts and console logs are retained. CSV cumulative counts are
   the union of observed adjacent-PC transitions from the same instrumented
   kernel build, not a sum double-counting overlap. Only
   `kernel/sysproc.c` and `kernel/sysfile.c` have compiler tracing; called
   allocator/filesystem/driver/scheduler implementations are not thereby
   instrumented. This is **not full-kernel CFG coverage** or a coverage percentage.
3. **Synthetic educational checks:** EDU001–EDU005 run in isolated host mock
   state, followed by fixture minimization/replay verification. Diagnostics and
   identities are printed with a synthetic label. They never contribute to the
   measured coverage CSV/PNG, and **do not represent five kernel vulnerabilities**.

Normal and private guest filesystem writes use QEMU snapshot mode. A hash check
confirms the existing normal disk remains unchanged during the demo. Build steps
can legitimately update build outputs beforehand. Each invocation creates a new
run ID across the six category directories under `artifacts/` (or `--output-dir`) and never overwrites
earlier runs. Build/kernel hashes and the build mode are recorded for context.
Failure produces a nonzero CLI exit and a FAIL summary with its stage; missing
coverage is not replaced by simulated/cached data. Incomplete measured runs do
not produce a successful graph.

## Outputs and plotting

Each run creates matching `<run>` directories in all six categories:

- `artifacts/reports/<run>/summary.json`: phase statuses, real observed checks, kernel hashes, coverage
  scope, fixture outcomes and normal-disk preservation.
- `artifacts/logs/<run>/` and `artifacts/coverage/<run>/raw_observations/`:
  evidence for actual guest observations.
- `artifacts/coverage/<run>/measured_coverage.csv` and `measured_coverage.png`: **only real selected-hook
  observations**, indexed by completed workload. No artificial start row or
  growth is inserted.
- `artifacts/fixtures/<run>/`: host-only diagnostic results.
- `artifacts/reproducers/<run>/`: original/reduced synthetic sequences.
- `artifacts/replay/<run>/`: fresh identity-preserving replay summaries.

Replot the recorded data without rerunning QEMU:

```sh
python3 scripts/plot_coverage.py --input artifacts/coverage/<run>/measured_coverage.csv --output artifacts/coverage/<run>/measured_coverage.png
```

The [plotter](./plot_coverage.py) requires `total_cov_edges` and exactly one of
`iter`/`workload_index`; use `--index-column` if both exist. It checks unique
headers, row widths, nonnegative uint64 integer counts, strictly increasing
indices, nondecreasing cumulative coverage, and any elapsed-time/cumulative-case
columns. It does not repair, smooth, interpolate, cumulate inconsistent input,
invent missing rows or merge different sources.

Paired metadata selects labels:

| `origin` | `coverage_kind` | Graph meaning |
| --- | --- | --- |
| `simulation` | `synthetic_labels` | Explicitly simulated; not kernel measurements |
| `qemu` | `selected_hook_transitions` | Measured selected-hook transitions |
| Metadata absent | Metadata absent | Reported counts with **unverified provenance** |

Mixed, partial or incompatible provenance is rejected. Metadata is a declaration,
not independent proof of authenticity; retain raw guest logs. The demo derives
counts directly from those logs/results. Legacy local simulator artifacts are
left untouched and are not evidence of measured kernel coverage. PNG titles and
metadata retain this distinction, including in headless environments. Step
lines carry the last recorded value forward as a display convention; markers
identify the actual observations. Output is PNG even with a custom extension.

## What differs from live-branch fuzzing

There is no randomized campaign, mutation queue, coverage-guided exploration,
real crash discovery, or kernel-failure minimization in this second demo; see the
first section for those. Passing fixed
workloads proves only those observed checks passed. Kernel addresses/coverage
can change with builds, and timing is not a benchmark. The finite-buffer tracing
and per-process/export concurrency limitations remain as documented in
[the kernel-hook scope](../fuzzer/README.md). Host fixtures validate controlled
diagnostic concepts and identity-preserving replay, not real kernel defects.

## Validation observed in this checkout

The end-to-end script completed with PASS: normal `forktest` and `usertests -q`
reported success, all five isolated host fixtures/replays verified, and the
normal disk hash was unchanged. Measured cumulative transitions across the three
workloads were **30, 37, 39**, with zero dropped PCs. Counts were independently
recomputed from the saved raw `KCOV_*` logs and matched the CSV. These are this
run's observations, not numbers the script assumes or fabricates.

Python validation: **70 passed, 223 subtests passed**, with 13 dependency-level
Matplotlib/Pyparsing deprecation warnings. All five C harness configurations
passed with UBSan. Plot tests use synthetic temporary CSVs solely to test
validation/rendering; demo unit tests mock QEMU and are not empirical evidence.
The successful real QEMU run is recorded separately from those tests.
