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
