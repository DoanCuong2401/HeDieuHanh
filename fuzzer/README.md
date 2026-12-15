# Kernel-hook scope and reliability checks

For the reproducible ordinary-workload demonstration and provenance-aware
plotting workflow, see [Safe local xv6 demo](../scripts/DEMO.md).

## Campaigns on real kernels

[kernel_campaign.py](./kernel_campaign.py) fuzzes `kernel/fuzzkernel` (mask 0, the
control) or `kernel/bugkernel-<mask>` with the defects from
[kbugs.h](../kernel_patches/kbugs.h).

- **Inputs:** `SyscallGrammar` scenarios from one seed. Console I/O, reads that
  must block forever and `kill(1)` are removed. `kill(1)` makes unmodified xv6
  panic with `init exiting`; that is stock behaviour and would hide other results.
- **Findings:** only guest panics and sanitizer warnings, deduplicated by message.
  Timeouts are counted as hang candidates. On the control kernel they come from
  one process filling a 512-byte pipe that it alone could drain.
- **Detectors** in both kernels: free-page poison, page state (double free), a
  redzone behind each `struct pipe`, and the free-page count around the worker
  process. Other allocations have no redzone, and reads of freed memory are
  not detected.
- **Reduction:** [minimizer.py](./minimizer.py) with a fresh boot per candidate and
  the same diagnostic required.
- **Attribution:** the reduced input is rerun on single-defect kernels
  (`sufficient`) and on kernels with one defect removed (`necessary`). A defect
  counts as found only if it reproduces the failure alone.
- **Output:** `coverage.csv`, `iterations.csv`, `summary.json`, `cases/*.json`
  (seed, configuration, kernel hash, original and reduced input, replay result)
  and the guest consoles in `logs/`.

The sections below describe the remaining components. Statements there that no
guest fault is enabled refer to the host fixtures, the normal kernel and the
control kernel.

## Observations versus simulation

| Path | What it measures | What it does not establish |
| --- | --- | --- |
| `fuzzer.py` default CLI and `scripts/replay_bug.sh` | A Python state machine: operation names, synthetic transitions and two artificial outcomes | Kernel execution, kernel bugs, or real PC/edge coverage |
| `Xv6Runner` in [xv6_runner.py](./xv6_runner.py) | Actual guest syscall returns/status and explicit `KCOV_*` records from a separate instrumented kernel | Full-kernel CFG coverage or correctness of all syscalls |
| Normal xv6 kernel | Allocator poison integrity checks; optional resource-accounting scopes | Compiler PC tracing: the normal build has none |

### Runner interfaces and configuration

[results.py](./results.py) supplies one immutable `RunResult` interface shared
by the simulator and adapter. `origin=simulation` uses
`coverage_kind=synthetic_labels`; `origin=qemu` uses
`coverage_kind=selected_hook_transitions`. Campaign CSVs and saved cases include
both fields, and the campaign rejects mixed provenance, including minimizer
probes. The legacy CSV column `total_cov_edges` is retained for plotting
compatibility: interpret it using `coverage_kind`, never by the column name alone.
Infrastructure errors propagate and are not saved as discovered failures.

The CLI defaults to simulation; real execution requires `--backend qemu`:

```sh
python3 -m fuzzer.fuzzer --backend simulation --iters 100 --seed 42 --log /tmp/demo-simulation.csv --out-dir /tmp/demo-simulation-cases
python3 -m fuzzer.fuzzer --backend qemu --iters 1 --length 0 --timeout 30 --log /tmp/demo-qemu.csv --out-dir /tmp/demo-qemu-cases
```

The empty QEMU workload checks boot/executor completion only; it does not
exercise syscall coverage. For a meaningful nonblocking workload, use the
explicit adapter example below. Random workloads may legitimately block.
The host replay script rejects cases marked `origin=qemu`, rather than
reinterpreting real observations as synthetic outcomes. Older unmarked replay
cases retain the script's explicitly documented simulation semantics.

Invalid iteration/operation counts, seeds, timeouts, command encodings, executable
names and path types are rejected. CPU count is limited to xv6's 1–8 harts.
Malformed scenarios are rejected before build/launch where possible. Separate
QEMU exit, guest exit, timeout, panic, warning and incomplete statuses are retained;
successful adapter completion requires ordered return records for every operation.
Build/image-tool timeouts remain infrastructure errors with available output.

### Scenario wire validation

The guest accepts `XFU1`, a little-endian 32-bit operation count, then 32-byte
records (`uint32 code`, `uint32 text_len`, three `uint64` arguments) followed by
raw text. Codes 1–8 are open/read/write/close/pipe/fork/kill/sbrk. Host integers
retain their low 64 bits; int-taking xv6 calls then consume the native low 32 bits.
Limits are 4096 operations, 131072 input bytes and text shorter than 65536 bytes.
Paths are nonempty and NUL-free; writes can include NUL bytes. Other operations
have no text. These limits are independent; the byte limit may reject a scenario
below the operation limit. Before any generated syscall runs, the guest validates
the complete file, including truncated records, unknown codes, trailing bytes,
embedded-NUL paths and oversized input. Rejection reports guest status 2 without
executing even a valid prefix. This is protocol validation, not a claim that raw
boundary syscall arguments will succeed or cannot fault/block the user process.

The existing local CSV and PNG from the simulator are **simulation coverage
labels**, even though their column/axis says "edges". They must not be presented
as kernel coverage. They are not replaced by these checks. Trap `sepc`, arbitrary
addresses, and simulator labels are not accepted by the adapter as coverage.
The low-level `qemu_runner.extract_pcs` does parse trap PCs for diagnostics; its
generic `pcs` list is deliberately not used to construct adapter coverage.

## Selected compiler hooks, buffer and export

[runner.mk](./runner.mk) applies `-fsanitize-coverage=trace-pc` **only** to copies
of `kernel/sysproc.c` and `kernel/sysfile.c`. Separate copies of syscall dispatch,
printing and process lifecycle code enable control/export/reset, but are not
compiler-instrumented. Called filesystem, allocator, scheduler, pipe and driver
implementations do not become traced just because their syscall wrappers are.
Never instrument the callback, printing, sanitizer or their dependencies: doing
so can recursively invoke the tracing hook.

- Static process-slot buffers start zeroed; begin resets count and drop count.
  Allocation/reaping resets the slot under the process lock, including failed
  allocations. Fork children do not inherit an active trace. PID checks are a
  second defense against attributing stale slots to new owners.
- Control syscall 64 is present only in the fuzz kernel. It accepts `fuzzexec`
  processes, start/end actions, nonnegative indices, and executor codes 1–8.
  Nested starts and mismatched ends are rejected. The process name is a
  convenience gate, **not authentication or a security boundary**.
- The callback records the compiler call site's return PC, not interrupted
  `sepc`. Capacity is 256 retained PCs per operation. Consecutive duplicate PCs
  are suppressed while space remains. Once full, later hits are dropped and a
  saturating counter records them, including duplicate hits. Bounds checks
  precede both previous-item reads and export. Corrupt counts deactivate tracing
  and emit `KCOV_INVALID`; the adapter rejects that observation.
- `KCOV_HIT` exports retained items immediately. `KCOV_BEGIN`, indexed
  `KCOV_PC`, and `KCOV_END` export the final bounded trace. Panic tries to dump
  the current active trace before the UART is frozen; it emits no fake syscall
  return. Exit/kill may have only live prefix records, and timeout can interrupt
  a dump. A `complete` dump can still be capacity-truncated: inspect `dropped`.
- Host coverage is the set of adjacent retained-PC pairs **within each process
  and operation**. It is an observed selected-hook transition metric, not a
  complete set of machine-code CFG edges. No transitions bridge operations or
  processes. Addresses can change when the kernel/toolchain changes.

### Concurrency contract

A running xv6 process is its trace slot's only writer. Reset runs under its
process lock before execution or after reaping; the scheduler serializes process
execution even if it migrates. No currently instrumented function runs in an
interrupt handler, and there are no external readers of live trace memory.
The supported export setup is **one hart and one tracked worker**, as used by
`Xv6Runner`. Console records across concurrent tracked workers are not an atomic
transport; multi-hart tracing/reentrancy is not validated. Do not extend the
instrumentation to interrupt paths without redesigning synchronization.

## Allocator poison and resource accounting

See [kcov_san.c](../kernel_patches/kcov_san.c),
[kcov_san.h](../kernel_patches/kcov_san.h), and
[kalloc.c](../kernel/kalloc.c).

- Boot `freerange` initializes every free page through `kfree`. Pages are filled
  with `0xDF` **before** publication on the allocator's locked free list.
  Allocation checks all bytes except the free-list link prefix while holding
  the allocator lock, before following that link or replacing poison with `5`.
  Page sizes have a compile-time equality assertion. Failed allocations do not
  increment allocation totals.
- A changed byte reports reason, page, first mismatching offset/address and
  totals, then panics. Merely finding poison is normal: `kcov_san_scan` is a
  bounded byte-search helper, not a general live-memory sanitizer.
- Detection happens only when the page is reused. Reads-after-free, writes of
  the same poison byte, metadata-prefix corruption, corruption overwritten by
  a later free, and general live-object out-of-bounds accesses are not detected.
  There is no general double-free detector. Hooks require valid, exclusively
  owned pages; they do not make invalid allocator use safe.
- Global 64-bit totals are atomic, but the allocation/free pair is not a single
  transactional snapshot. Free totals include boot initialization, so totals
  alone are not outstanding-allocation/leak counts. Counter overflow is not a
  supported diagnostic workload.
- Opt-in task scopes belong to the executing process, not a hart. Nested scopes
  are rejected. Page events are automatic; generic resources require explicit
  acquisition/release hooks, currently exercised only by host tests. Budgets
  represent expected net retention, including negative deltas. A mismatch logs
  a warning; the scope is detached before logging, preventing duplicate reports.
- The process scope pointer is cleared at allocation/reaping. Exit ends an
  active scope while its kernel stack is alive, after descriptor/cwd cleanup,
  but **before** later page-table/process reclamation. Counts are attributed to
  the executing process, not the original resource owner. They are not identity
  tracking: unrelated allocations and frees can cancel. Legitimate persistent
  resources need budgets; do not wrap every syscall with an assumed zero delta.
- Interrupt handlers currently do not allocate/free pages; future interrupt
  hooks must not charge unrelated work to an interrupted process's scope.

## Fault policy

`PLANTED_BUG_MASK` remains zero by default. No fixture trigger syscall/opcode is
added. The enabled fixture harness uses a mock page allocator and caught host
panics; it never enables faults in either QEMU kernel. Existing fixtures contain
deliberate UAF/double-free/leak operations when explicitly enabled, so they are
not a proof of non-exploitability and should not be enabled for these regression
checks. Buffer/size fixtures use bounded models and explicit reports rather
than demonstrating a general-purpose overflow detector.

The QEMU fuzz kernel now links its own `fuzz_planted_bugs.o`, compiled with
`-UPLANTED_BUG_MASK -DPLANTED_BUG_MASK=0`. It does not reuse the normal kernel's
potentially previously enabled fixture object. The adapter also requests mask
zero when building. `build=False` assumes the caller supplied a current,
appropriately configured prebuilt kernel.

### Five safe, independent synthetic fixtures

[educational_fixtures.py](./educational_fixtures.py) contains a separate host-only
suite. All state is local to each invocation, no unsafe native operation or
kernel change is performed, and importing the module runs nothing. The API
requires `enabled=True`; its CLI requires explicit `--run-all`. These checks are
not automatically mixed into normal execution, campaigns or guest coverage.

| Unique ID | Safe mechanism | Expected diagnostic |
| --- | --- | --- |
| EDU001 | Change an owned mock byte, then scan; no freed-memory access | `EDU001 mock poison mismatch offset=63 expected=0xdf observed=0x00` |
| EDU002 | Reject length 65 against capacity 64 without writing | `EDU002 mock bounds rejected requested=65 capacity=64` |
| EDU003 | Detect a missing bookkeeping token before a second release; no OS release | `EDU003 duplicate release rejected resource=mock-resource` |
| EDU004 | Compare operands against a 64-bit bound before multiplication/allocation | `EDU004 checked multiplication overflow count=9223372036854775809 size=2` |
| EDU005 | Compare local integer counts; no actual allocation or leak | `EDU005 resource imbalance allocated=2 released=1 expected_delta=0 outstanding=1` |

Each has its own named test in
[test_educational_fixtures.py](../tests/test_educational_fixtures.py), checking its
exact diagnostic, detection, ID, `origin=synthetic_fixture` and deterministic
repeatability even after all other fixtures execute. Run explicitly with:

```sh
python3 -m fuzzer.educational_fixtures --run-all
```

**Detecting these five synthetic fixtures is not discovering five real kernel
vulnerabilities.** They validate diagnostic/validation concepts in controlled
mock state; they do not establish detection of corresponding kernel defects or
certify the older opt-in kernel fixtures as non-exploitable.

### Fixture minimization records and verified replay

[fixture_minimization.py](./fixture_minimization.py) reduces sequences of atomic
host fixture checks. Each original sequence contains five no-ops, the target
fixture, and a different fixture as a decoy. The sequence stops at its first
detected diagnostic. Thus simply preserving "any detection" can change identity;
the reducer additionally preserves `(origin, fixture_id, exact diagnostic)`.
Every invocation has fresh mock state and never imports or calls QEMU.

All five records reduced **7 steps to 1**, preserving the target fixture. Three
fresh observations of each original and reduced sequence match the canonical
diagnostic and identity. Each reduced sequence is single-deletion minimal: its
only invocation cannot be removed while retaining the target outcome. This
does **not** minimize the internal byte operations, arguments, or a real kernel
reproducer; fixtures are atomic, and global-minimum claims are not made.

| Fixture | Saved original/reduced sequences and evidence |
| --- | --- |
| EDU001 | [Poison mismatch record](../artifacts/reproducers/educational/EDU001.json) |
| EDU002 | [Bounds validation record](../artifacts/reproducers/educational/EDU002.json) |
| EDU003 | [Duplicate bookkeeping release record](../artifacts/reproducers/educational/EDU003.json) |
| EDU004 | [Checked arithmetic record](../artifacts/reproducers/educational/EDU004.json) |
| EDU005 | [Resource imbalance record](../artifacts/reproducers/educational/EDU005.json) |

Each versioned JSON record contains `fixture_id`, `original_sequence`,
`reduced_sequence`, `original_length`, `reduced_length`, `expected_diagnostic`,
`observed_diagnostic` and detailed `reproducibility` evidence: repeated original
and reduced observations, PASS status, determinism, preserved failure identity,
and single-deletion minimality. Records use `origin=synthetic_fixture` and are
not added to kernel-coverage data or counted as discovered kernel vulnerabilities.

Explicitly generate records or replay a saved one from the repository root:

```sh
python3 -m fuzzer.fixture_minimization --generate-all
bash scripts/replay_bug.sh artifacts/reproducers/educational/EDU001.json
```

Generation is disabled without `--generate-all` (API: `enabled=True`); existing
files are preserved using exclusive creation and numbered filenames on repeats.
Invoking replay explicitly opts in to the saved host fixture record. It reruns
both sequences three times per saved record, checks expected diagnostics against
the fixture registry, verifies ordered-subsequence/length claims, recomputes
single-deletion minimality, and compares all saved observations. A stored PASS
flag is not trusted. Unknown IDs, changed diagnostics, lengths, identities or
evidence cause a nonzero exit. JSON booleans cannot be replaced with integer
lookalikes. Output explicitly includes `kernel_bug_reproduction=false`.

Legacy simulation cases remain supported; a saved `case_id`, when present,
must match fresh simulation. QEMU records remain rejected by this host-only
replay script; it never presents fixture replay as actual kernel bug reproduction.

Observed validation: **61 Python tests and 197 subtests passed**; all five C
harness configurations passed with UBSan. Every saved fixture record was replayed
twice with byte-identical output and unchanged file hashes, confirming deterministic
replay and identity preservation. Negative tests cover tampering and wrong failure
identity, and subprocess tests cover paths with spaces and a different working
directory. No kernel source/build changes or guest fault execution were needed
for this fixture-only validation.

## Reproduce checks

Activate the existing environment if present. Run from the repository root:

```sh
python3 scripts/check_kernel_hooks.py
python3 -m pytest tests/ -v
make -B kernel_patches/planted_bugs.o PLANTED_BUG_MASK=0
make -j"$(nproc)" kernel/kernel fs.img fuzz-build PLANTED_BUG_MASK=0
```

The targeted forced object rebuild prevents a previously enabled fixture object
from surviving a make-variable change; it does not clean or rebuild the project
from scratch. The same build is available as the VS Code task "Validate xv6
kernel hooks (faults disabled)". The host harness runner uses temporary binaries,
`-Wall -Wextra -Werror`, and undefined-behavior checks; set `TMPDIR` if the system
temporary directory is not writable.

Host harnesses cover buffer canaries/capacity/reset, corrupt-count rejection,
control pairing, independent mock process slots, panic export, PID reuse,
poison mismatches, balance/imbalance and four concurrent host threads performing
512 allocation/free pairs. They do not emulate xv6 locks, the scheduler or harts.
Python protocol tests use synthetic records and do not establish guest behavior.

For a non-injecting real instrumented smoke check, after the build:

```python
from fuzzer.xv6_runner import Xv6Runner

result = Xv6Runner(build=False, timeout=30)([
    {"name": "open", "args": ["README", 0]},
    {"name": "read", "args": [3, 16]},
    {"name": "close", "args": [3]},
])
assert result.status == "completed" and result.guest_exit == 0
print(result.returns, len(result.pcs), len(result.coverage))
```

Every adapter call boots a private filesystem with snapshot writes; generated
children exit immediately rather than replaying the suffix. Blocking reads and
full pipes can cause legitimate timeouts, not necessarily kernel defects.

For normal regression, use `run_qemu` with `ls`, `echo hello`, `forktest` and
`usertests -q`, `timeout=300`, `cpus=3`. Check actual console success markers,
`timed_out=False`, QEMU exit zero, and no panic. Snapshot mode preserves the
existing disk image. QEMU's exit status is distinct from guest-program status.

## Observed checks in this review

- All five host harness configurations passed with UBSan, including default
  disabled and isolated mock-enabled fixtures. No guest fault injection ran.
- Normal and fuzz kernels built successfully with fixture mask zero.
- Symbol checks confirmed no control hook in the normal kernel, compiler
  callbacks in only the selected fuzz syscall objects (not normal syscall
  objects), and only a `printk` reference in the disabled fixture object.
- Two real single-hart instrumented runs each executed 11 operations: open,
  read, close, pipe, zero-length read, both pipe closes, three forks and
  `sbrk(0)`. Each completed with guest/QEMU exit zero, 11 complete traces,
  104 retained PCs, 39 unique selected-hook transitions, zero dropped hits,
  and one traced worker PID. These figures are observations of this build and
  workload, not expected universal counts or a coverage percentage.

- Normal three-hart snapshot regression listed the existing filesystem,
  printed `hello`, reported `fork test OK`, and ended `usertests -q` with
  `ALL TESTS PASSED`. Protection tests printed trap diagnostics and then `OK`.
  QEMU exited zero, with no timeout, kernel panic or coverage records.
- Final Python suite: **35 passed, 119 subtests passed**. This includes all
  previously passing grammar, minimizer and runner tests.

The build regenerates the currently tracked `kernel/fuzzkernel` binary; it is
left as a local build change. No commits, pushes or merges are performed.

### Runner-interface and synthetic-fixture follow-up

- Final full suite: **52 passed, 167 subtests passed**; all earlier tests remain
  passing. All five host C harness configurations also passed with UBSan.
- EDU001–EDU005 each independently produced its exact expected synthetic
  diagnostic. No guest fixture trigger was introduced or executed.
- Normal/fuzz builds passed. The separate forced-disabled fuzz fixture object
  had only a `printk` dependency in the symbol check.
- A real open/read/close scenario returned `(3, 16, 0)` and produced three
  traces with 30 selected-hook transitions. Eight malformed files (magic,
  truncation, opcode, trailing bytes, count, NUL path, invalid suffix after a
  valid prefix, and oversized file) each returned guest status 2 without any
  `FUZZ_OP` execution record; QEMU exited zero. These are input-validation
  checks, not injected kernel faults. Normal kernel `echo hello` and `forktest`
  also passed with no coverage records.
- Explicit CLI checks retained provenance in CSV: simulation produced 84
  synthetic labels/two artificial outcomes over 20 iterations; the empty real
  QEMU scenario produced zero selected-hook transitions/zero outcomes. These
  metrics are intentionally not presented as equivalent coverage or discoveries.
- Original local artifacts were not overwritten. Test campaign outputs used
  scratch directories. This follow-up ran a normal smoke check, not a repeat of
  the full normal `usertests -q` regression reported above.
