# Memory Accounting

## Implementation

The physical page allocator maintains six statistics:

- total_pages
- free_pages
- allocated_pages
- alloc_count
- free_count
- peak_allocated

Statistics are protected by the allocator spinlock.

The san_get_mem_stats() API returns a consistent snapshot.

Initialization of the free list is excluded from
the runtime free counter.

## Consistency requirements

total_pages = free_pages + allocated_pages

allocated_pages = alloc_count - free_count

peak_allocated >= allocated_pages

## Verified CPU1 integration result

Total pages: 32733
Free pages after test: 32733
Allocated pages after test: 0
Allocation count: 3
Free count: 3
Peak allocated: 3

Three physical pages were allocated and released
successfully during the controlled boot-time test.

## Regression results

- Coverage CPU1: PASS
- Coverage CPU4: PASS
- Usertests CPU1: PASS
- Memory Accounting CPU1: PASS

## Limitations

Memory accounting provides aggregate resource statistics.

Outstanding allocations are not necessarily memory leaks.

The current implementation does not provide ownership
tracking or complete memory leak attribution.

The boot-time integration test does not establish
concurrent allocation correctness across multiple CPUs.

## Repeated Memory Recovery Test

- Allocation and release cycles: 100
- CPU1: PASS
- CPU4: PASS
- Free-page recovery: PASS
- Allocation counter consistency: PASS
- Release counter consistency: PASS

Evidence:

- results/functional/memory-recovery-cpu1.log
- results/functional/memory-recovery-cpu4.log

This test verifies repeated sequential resource recovery
during kernel initialization.

It does not establish concurrent allocator correctness
or complete memory leak attribution.

## Memory Snapshot Comparison

The san_mem_compare() API compares two consistent
allocator snapshots.

Supported results:

- SAN_MEM_BALANCED
- SAN_MEM_OUTSTANDING
- SAN_MEM_BASELINE_CHANGED
- SAN_MEM_INVALID

### Verified results

- Synthetic comparison CPU1: 8/8 PASS
- Synthetic comparison CPU4: 8/8 PASS
- Live outstanding detection CPU1: PASS
- Live outstanding detection CPU4: PASS
- Live resource recovery CPU1: PASS
- Live resource recovery CPU4: PASS

The controlled live test allocates three physical pages,
detects the outstanding allocation, releases the pages,
and confirms that memory usage returns to its baseline.

Evidence:

- results/memory-leak-validation/summary.csv
- results/memory-leak-validation/compare-cpu1.log
- results/memory-leak-validation/compare-cpu4.log
- results/memory-leak-validation/live-cpu1.log
- results/memory-leak-validation/live-cpu4.log

### Limitations

Outstanding allocations are not necessarily memory leaks.

Snapshot comparison detects aggregate resource differences
in controlled workloads. It does not establish allocation
ownership, leak attribution, or correctness under arbitrary
concurrent workloads.

## Per-process Address-space Accounting

Each process maintains four address-space statistics:

- current_bytes
- peak_bytes
- grow_count
- shrink_count

Statistics are initialized in allocproc(), updated in
growproc(), initialized for children in kfork(), updated
after successful exec(), and cleared in freeproc().

Peak size is retained across exec() within the same PID.

### Verified results

- Process consistency CPU1: 8/8 PASS
- Process consistency CPU4: 8/8 PASS
- Worker statistics CPU1: 4/4 PASS
- Worker statistics CPU4: 4/4 PASS
- Grow operations per worker: 20
- Shrink operations per worker: 20
- Peak size delta per worker: 65536 bytes
- File integrity CPU1 and CPU4: PASS
- Coverage child tests CPU1 and CPU4: PASS

Evidence:

- results/memory-ownership/summary.csv
- results/memory-ownership/cpu1.log
- results/memory-ownership/cpu4.log
- results/memory-ownership/stats-cpu1.log
- results/memory-ownership/stats-cpu4.log
- results/memory-ownership/validation-cpu1.log
- results/memory-ownership/validation-cpu4.log

### Limitations

Address-space size is not equivalent to physical memory
ownership.

The statistics do not identify leaked physical pages
or establish complete memory leak attribution.

The worker validator is specific to an isolated
memlifecycle test with one parent and four children.

## Physical Page Ownership Tracking

The physical page metadata table records allocation state,
resource category and explicit process ownership.

### Supported resource categories

- Kernel resources
- User physical memory
- Page tables
- Trapframes
- Coverage buffers
- Temporary buffers
- Unclassified allocations

### Process ownership

Explicit PID ownership is recorded for:

- User physical pages
- User page-table pages
- Trapframes
- Coverage buffers

Page-table ownership is inherited during normal address-space
allocation. Shared and kernel-owned resources are not assigned
to an individual process.

Ownership metadata is cleared when a physical page is freed.

### Verified results

| Test | CPU1 | CPU4 |
|---|---|---|
| Page inventory | 9/9 PASS | 9/9 PASS |
| Page classification | 9/9 PASS | 9/9 PASS |
| Initial ownership cleanup | 8/8 PASS | 8/8 PASS |
| Full ownership cleanup | 9/9 PASS | 9/9 PASS |
| Owned pages recovered | 101 | 101 |
| Remaining owned pages | 0 | 0 |
| Automatic log validation | PASS | PASS |
| Default system regression | PASS | PASS |

Across both configurations, 202 owned physical pages were
accounted for during process cleanup.

### Evidence

See results/physical-page-ownership/summary.csv and the
associated CPU1 and CPU4 validation logs.

### Limitations

The validation demonstrates resource accounting and cleanup
for explicitly tracked pages under the tested workloads.

It does not establish complete detection of arbitrary kernel
memory leaks, shared-resource leaks or untracked allocations.

The log validator is specific to the recorded test workload.
The metadata table and synchronization operations introduce
additional memory and runtime overhead.

Memory leak detection remains partial outside the verified scope.
