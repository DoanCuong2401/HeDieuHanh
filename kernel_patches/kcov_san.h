#ifndef XV6_KCOV_SAN_H
#define XV6_KCOV_SAN_H

// Include kernel/types.h before this header.
#define KCOV_SAN_POISON 0xDF
#define KCOV_SAN_PAGE_SIZE 4096

#define KCOV_SAN_PC_CAPACITY 256

struct kcov_san_buffer {
  uint64 count;
  uint64 pcs[KCOV_SAN_PC_CAPACITY];
};

// Caller-owned storage: prefer static/per-process storage, not the small
// kernel stack. Initialize before use. Only pcs[0..count) are valid; reset
// empties the buffer logically without clearing old array contents.
// The caller must serialize record/reset/read, or use a single-writer buffer
// per process/CPU with interrupt/reentrancy and migration handled by the hook.
void kcov_san_init(struct kcov_san_buffer *buffer);
void kcov_san_reset(struct kcov_san_buffer *buffer);
void kcov_san_record_pc(struct kcov_san_buffer *buffer, uint64 pc);

enum kcov_san_resource {
  KCOV_SAN_PAGES,
  KCOV_SAN_RESOURCES, // Other resource units, reported explicitly by the caller.
  KCOV_SAN_RESOURCE_KINDS
};

struct kcov_san_resource_count {
  uint64 allocated;
  uint64 freed;
  long expected_delta; // Expected allocated - freed; may be negative.
};

struct kcov_san_task {
  const char *name;
  int pid;
  uint64 id;
  struct kcov_san_resource_count counts[KCOV_SAN_RESOURCE_KINDS];
};

// Opt-in task/syscall scopes. Storage and name must outlive the scope; a
// stack-local task is fine if every returning path ends it. kexit() ends an
// active scope while the task's stack is still alive.
// begin returns -1 outside process context or when a scope is already active.
// Pages are counted automatically; other resource hooks call resource_alloc/
// resource_free ONLY after a successful acquisition/release (one unit/call).
// expected_* specify the net change, NOT a requirement that all syscalls be
// balanced: transferred/persistent resources must be included in the budget.
// end detaches before logging, returns 0 if matched, 1 if warned, -1 on misuse.
// This is count accounting, not identity/ownership tracking: equal numbers of
// unrelated allocations/frees can cancel. It is not a proof of leak freedom.
int kcov_san_task_begin(struct kcov_san_task *task, const char *name, uint64 id,
                        long expected_pages, long expected_resources);
int kcov_san_task_end(struct kcov_san_task *task);
void kcov_san_resource_alloc(enum kcov_san_resource kind);
void kcov_san_resource_free(enum kcov_san_resource kind);

struct kcov_san_stats {
  uint64 allocations;
  uint64 frees;
};

// First poison byte's offset, or -1 if none. A zero length reads nothing.
long kcov_san_scan(const void *addr, uint len);

// Hooks for valid, exclusively owned pages. Free counts include boot-time
// freerange(); failed kalloc() calls are not counted. on_alloc checks that
// freed memory is unchanged, except for the allocator's metadata prefix.
void kcov_san_on_free(void *page);
void kcov_san_on_alloc(void *page, uint metadata_size);

// Atomic counter reads; the pair is not a transactional snapshot.
void kcov_san_get_stats(struct kcov_san_stats *stats);
void kcov_san_report(const char *reason, const void *page, uint offset)
  __attribute__((noreturn));

#endif
