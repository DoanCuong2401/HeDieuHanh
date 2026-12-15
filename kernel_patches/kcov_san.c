#include "kernel/types.h"
#include "kernel/param.h"
#include "kernel/riscv.h"
#include "kernel/spinlock.h"
#include "kernel/proc.h"
#include "kernel/defs.h"
#include "kcov_san.h"

static uint64 allocations;
static uint64 frees;

// A scope belongs to the executing process, not to a CPU or a global snapshot.
// It survives sleep/migration without counting another process's allocations.
// xv6 interrupt handlers currently do not allocate/free pages; future resource
// hooks in interrupt context must NOT charge unrelated work to this scope.
// Hook a bounded task or a syscall with a known retention policy, for example:
//   struct kcov_san_task task;
//   int tracked = kcov_san_task_begin(&task, "temporary-work", id, 0, 0) == 0;
//   ... perform work; use a common cleanup path, including on failure ...
//   if (tracked)
//     kcov_san_task_end(&task);
// Do not wrap all syscalls with zero budgets: fork/sbrk/pipe and even lazy
// copyin/copyout can legitimately retain pages. Normally end explicitly at
// the task boundary; kexit() also ends an active scope before its stack dies.
int
kcov_san_task_begin(struct kcov_san_task *task, const char *name, uint64 id,
                    long expected_pages, long expected_resources)
{
  struct proc *p = myproc();

  if (task == 0 || name == 0 || p == 0 || p->san_task != 0)
    return -1;
  memset(task, 0, sizeof(*task));
  task->name = name;
  task->pid = p->pid;
  task->id = id;
  task->counts[KCOV_SAN_PAGES].expected_delta = expected_pages;
  task->counts[KCOV_SAN_RESOURCES].expected_delta = expected_resources;
  p->san_task = task;
  return 0;
}

static void
resource_event(enum kcov_san_resource kind, int allocating)
{
  struct proc *p = myproc();

  if (p == 0 || p->san_task == 0 ||
      (uint)kind >= KCOV_SAN_RESOURCE_KINDS)
    return;
  struct kcov_san_resource_count *c = &p->san_task->counts[kind];
  if (allocating)
    c->allocated++;
  else
    c->freed++;
}

void
kcov_san_resource_alloc(enum kcov_san_resource kind)
{
  resource_event(kind, 1);
}

void
kcov_san_resource_free(enum kcov_san_resource kind)
{
  resource_event(kind, 0);
}

int
kcov_san_task_end(struct kcov_san_task *task)
{
  struct proc *p = myproc();
  int warned = 0;

  if (task == 0 || p == 0 || p->san_task != task)
    return -1;
  p->san_task = 0;
  for (uint i = 0; i < KCOV_SAN_RESOURCE_KINDS; i++) {
    struct kcov_san_resource_count *c = &task->counts[i];
    // Compare signed budgets without signed overflow or unsigned underflow.
    int matches;
    if (c->expected_delta >= 0)
      matches = c->allocated >= c->freed &&
                c->allocated - c->freed == (uint64)c->expected_delta;
    else
      matches = c->freed >= c->allocated &&
                c->freed - c->allocated == 0UL - (uint64)c->expected_delta;
    if (!matches) {
      printk("kcov_san: WARNING resource imbalance task=%s pid=%d id=%lu "
             "kind=%s allocated=%lu freed=%lu expected_delta=%ld "
             "outstanding=%lu excess_frees=%lu\n",
             task->name, task->pid, task->id,
             i == KCOV_SAN_PAGES ? "pages" : "resources",
             c->allocated, c->freed, c->expected_delta,
             c->allocated >= c->freed ? c->allocated - c->freed : 0UL,
             c->freed > c->allocated ? c->freed - c->allocated : 0UL);
      warned = 1;
    }
  }
  return warned;
}

void
kcov_san_init(struct kcov_san_buffer *buffer)
{
  kcov_san_reset(buffer);
}

void
kcov_san_reset(struct kcov_san_buffer *buffer)
{
  buffer->count = 0;
}

// RISC-V hook integration:
// - At chosen kernel basic blocks, call this with the active process/CPU's
//   buffer and the address of the instrumentation site. A manual assembly
//   hook can capture its local PC with AUIPC; preserve ABI registers normally.
// - With GCC -fsanitize-coverage=trace-pc, provide __sanitizer_cov_trace_pc(void)
//   in a separate, uninstrumented translation unit. In that callback,
//   (uint64)__builtin_return_address(0) captures the caller's return PC (ra),
//   identifying the instrumented site; pass it here with the active buffer.
//   Do not blindly subtract 4: RISC-V compressed instructions vary in size.
// - Keep this file AND the callback free of coverage instrumentation to avoid
//   recursion. Record only after the buffer is initialized; skip tracing when
//   no buffer is active and exclude interrupt/reentrant contexts or serialize
//   them. A per-CPU buffer also requires pinning against migration.
// - sepc in a trap handler is the interrupted PC, not a stream of every kernel
//   instruction. Recording sepc alone provides sampling, not basic-block KCOV.
// These are integration points; this module does not enable compiler tracing.
void
kcov_san_record_pc(struct kcov_san_buffer *buffer, uint64 pc)
{
  uint64 count = buffer->count;

  // Check capacity BEFORE indexing, including the previous-entry lookup.
  // Once full, keep the existing trace and drop new PCs until reset.
  if (count >= KCOV_SAN_PC_CAPACITY)
    return;
  if (count != 0 && buffer->pcs[count - 1] == pc)
    return;
  buffer->pcs[count] = pc;
  buffer->count = count + 1;
}

long
kcov_san_scan(const void *addr, uint len)
{
  const uchar *bytes = addr;

  for (uint i = 0; i < len; i++) {
    if (bytes[i] == KCOV_SAN_POISON)
      return i;
  }
  return -1;
}

void
kcov_san_on_free(void *page)
{
  memset(page, KCOV_SAN_POISON, KCOV_SAN_PAGE_SIZE);
  __atomic_fetch_add(&frees, 1, __ATOMIC_RELAXED);
  kcov_san_resource_free(KCOV_SAN_PAGES);
}

void
kcov_san_on_alloc(void *page, uint metadata_size)
{
  const uchar *bytes = page;

  if (metadata_size > KCOV_SAN_PAGE_SIZE)
    kcov_san_report("invalid metadata size", page, metadata_size);

  // A freed page should still contain poison. Finding poison here is normal;
  // a changed byte is evidence of a write after free, not a residual poison.
  for (uint i = metadata_size; i < KCOV_SAN_PAGE_SIZE; i++) {
    if (bytes[i] != KCOV_SAN_POISON)
      kcov_san_report("freed page modified", page, i);
  }
  __atomic_fetch_add(&allocations, 1, __ATOMIC_RELAXED);
  kcov_san_resource_alloc(KCOV_SAN_PAGES);
}

void
kcov_san_get_stats(struct kcov_san_stats *stats)
{
  stats->allocations = __atomic_load_n(&allocations, __ATOMIC_RELAXED);
  stats->frees = __atomic_load_n(&frees, __ATOMIC_RELAXED);
}

void
kcov_san_report(const char *reason, const void *page, uint offset)
{
  struct kcov_san_stats stats;

  kcov_san_get_stats(&stats);
  printk("kcov_san: %s page=%p offset=%u address=%p alloc=%lu free=%lu\n",
         reason, (void *)page, offset, (void *)((uint64)page + offset),
         stats.allocations, stats.frees);
  panic("kcov_san: page integrity failure");
}
