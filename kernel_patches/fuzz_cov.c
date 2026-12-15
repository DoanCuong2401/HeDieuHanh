#include "kernel/types.h"
#include "kernel/param.h"
#include "kernel/riscv.h"
#include "kernel/spinlock.h"
#include "kernel/proc.h"
#include "kernel/defs.h"
#include "kcov_san.h"
#include "fuzz_cov.h"

extern struct proc proc[NPROC];

// Process-owned scopes, never a CPU/global previous-PC stream. The runner uses
// one hart. No instrumented file is called by interrupt handlers. Do NOT add
// tracing to this file, kcov_san, printk, or their dependencies (recursion).
static struct trace {
  int pid;
  int active;
  int index;
  uint64 dropped;
  struct kcov_san_buffer buffer;
} traces[NPROC];

static void
dump(struct trace *t)
{
  t->active = 0;
  printk("\nKCOV_BEGIN pid=%d op=%d count=%lu dropped=%lu\n",
         t->pid, t->index, t->buffer.count, t->dropped);
  for (uint64 i = 0; i < t->buffer.count; i++)
    printk("KCOV_PC index=%lu pc=%p\n", i, (void *)t->buffer.pcs[i]);
  printk("KCOV_END\n");
}

// GCC inserts this at basic-block sites in the selected kernel objects. ra is
// the actual instrumented caller PC, not sepc sampling or a fabricated label.
void
__sanitizer_cov_trace_pc(void)
{
  struct proc *p = myproc();
  if (p == 0)
    return;
  struct trace *t = &traces[p - proc];
  if (!t->active || t->pid != p->pid)
    return;
  uint64 pc = (uint64)__builtin_return_address(0);
  // Keep path order; suppress consecutive duplicates, not all loop iterations.
  if (t->buffer.count && t->buffer.pcs[t->buffer.count - 1] == pc)
    return;
  if (t->buffer.count == KCOV_SAN_PC_CAPACITY) {
    t->dropped++;
    return;
  }
  kcov_san_record_pc(&t->buffer, pc);
  // Stream each retained item as well: a blocked syscall may never reach the
  // normal dump. This preserves its bounded prefix on a host-side timeout.
  printk("KCOV_HIT pid=%d op=%d index=%lu pc=%p\n", t->pid, t->index,
         t->buffer.count - 1, (void *)pc);
}

uint64
fuzz_cov_control(int action, int index, int code, uint64 result)
{
  struct proc *p = myproc();
  if (p == 0 || strncmp(p->name, "fuzzexec", sizeof(p->name)) != 0)
    return -1;
  struct trace *t = &traces[p - proc];
  if (action == 1) {
    t->active = 0;
    t->pid = p->pid;
    t->index = index;
    t->dropped = 0;
    kcov_san_reset(&t->buffer);
    printk("\nFUZZ_OP index=%d code=%d\n", index, code);
    t->active = 1;
  } else if (action == 0 && t->active && t->pid == p->pid) {
    dump(t);
    printk("FUZZ_RET index=%d value=%ld\n", index, result);
  } else {
    return -1;
  }
  return 0;
}

// panic() calls this in the fuzz-only printk object, BEFORE freezing UART.
// Even a syscall that never returns can export its bounded partial trace.
void
fuzz_cov_panic_dump(void)
{
  struct proc *p = myproc();
  if (p != 0) {
    struct trace *t = &traces[p - proc];
    if (t->active && t->pid == p->pid)
      dump(t);
  }
}
