// Isolated exporter test: real coverage module/buffer, fake process table and
// console. Including the module permits safe corruption of PRIVATE host state
// to verify bounds; no guest syscall or fault-injection hook is added.
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>

#include "../kernel_patches/fuzz_cov.c"

extern char *strstr(const char *, const char *);
struct proc proc[NPROC];
static struct proc *current;
static char output[131072];
static uint used;

struct proc *
myproc(void)
{
  return current;
}

int
printk(char *fmt, ...)
{
  va_list args;
  va_start(args, fmt);
  int n = vsnprintf(output + used, sizeof(output) - used, fmt, args);
  va_end(args);
  assert(n >= 0 && (uint)n < sizeof(output) - used);
  used += n;
  return n;
}

void
panic(char *reason)
{
  (void)reason;
  assert(0 && "unexpected host panic");
  __builtin_trap();
}

static void
clear_output(void)
{
  used = 0;
  output[0] = 0;
}

static void __attribute__((noinline))
site_a(void)
{
  __sanitizer_cov_trace_pc();
  asm volatile("" ::: "memory");
}

static void __attribute__((noinline))
site_b(void)
{
  __sanitizer_cov_trace_pc();
  asm volatile("" ::: "memory");
}

int
main(void)
{
  // No process, inactive scope, and invalid slots must not index the table.
  site_a();
  assert(fuzz_cov_control(1, 0, 1, 0) == ~(uint64)0);
  current = proc + NPROC;
  site_a();
  fuzz_cov_process_reset(current);
  assert(fuzz_cov_control(1, 0, 1, 0) == ~(uint64)0);
  current = &proc[0];
  current->pid = 10;
  site_a();
  assert(used == 0);
  assert(fuzz_cov_control(1, 0, 1, 0) == ~(uint64)0); // wrong name
  memmove(current->name, "fuzzexec", 9);
  assert(fuzz_cov_control(1, -1, 1, 0) == ~(uint64)0);
  assert(fuzz_cov_control(1, 0, 0, 0) == ~(uint64)0);
  assert(fuzz_cov_control(1, 0, 9, 0) == ~(uint64)0);
  assert(fuzz_cov_control(2, 0, 1, 0) == ~(uint64)0);
  assert(fuzz_cov_control(0, 0, 1, 0) == ~(uint64)0);

  assert(fuzz_cov_control(1, 0, 1, 0) == 0);
  assert(fuzz_cov_control(1, 1, 1, 0) == ~(uint64)0); // nested begin
  site_a();
  site_a();
  site_b();
  assert(traces[0].buffer.count == 2);
  assert(traces[0].buffer.pcs[0] != traces[0].buffer.pcs[1]);
  assert(fuzz_cov_control(0, 1, 1, 0) == ~(uint64)0);
  assert(fuzz_cov_control(0, 0, 2, 0) == ~(uint64)0);
  assert(fuzz_cov_control(0, 0, 1, ~(uint64)0) == 0);
  assert(strstr(output, "KCOV_BEGIN pid=10 op=0 count=2 dropped=0"));
  assert(strstr(output, "KCOV_HIT pid=10 op=0 index=0 pc="));
  assert(strstr(output, "KCOV_END\nFUZZ_RET index=0 value=-1"));
  assert(fuzz_cov_control(0, 0, 1, 0) == ~(uint64)0);
  uint old_used = used;
  site_a();
  fuzz_cov_panic_dump();
  assert(used == old_used);

  // Independent simultaneous scopes; changing the simulated executing
  // process must not concatenate PC streams or transfer active ownership.
  assert(fuzz_cov_control(1, 1, 2, 0) == 0);
  current = &proc[1];
  current->pid = 11;
  memmove(current->name, "fuzzexec", 9);
  assert(fuzz_cov_control(1, 7, 3, 0) == 0);
  site_b();
  assert(traces[1].buffer.count == 1 && traces[0].buffer.count == 0);
  current = &proc[0];
  site_a();
  assert(traces[0].buffer.count == 1 && traces[1].buffer.count == 1);
  clear_output();
  fuzz_cov_panic_dump();
  assert(strstr(output, "KCOV_BEGIN pid=10 op=1 count=1"));
  assert(!strstr(output, "FUZZ_RET"));
  old_used = used;
  fuzz_cov_panic_dump();
  assert(used == old_used); // one dump, even on repeated panic export

  // Fill through two distinct real host call sites, then check truncation.
  clear_output();
  assert(fuzz_cov_control(1, 2, 4, 0) == 0);
  for (uint i = 0; i < KCOV_SAN_PC_CAPACITY + 44; i++) {
    if (i & 1)
      site_b();
    else
      site_a();
  }
  assert(traces[0].buffer.count == KCOV_SAN_PC_CAPACITY);
  assert(traces[0].dropped == 44);
  traces[0].dropped = ~(uint64)0;
  site_a();
  assert(traces[0].dropped == ~(uint64)0);
  assert(fuzz_cov_control(0, 2, 4, 0) == 0);
  assert(strstr(output, "count=256 dropped=18446744073709551615"));

  // A corrupted count must not cause either previous-PC lookup or export OOB.
  clear_output();
  assert(fuzz_cov_control(1, 3, 5, 0) == 0);
  traces[0].buffer.count = ~(uint64)0;
  site_a();
  assert(!traces[0].active && strstr(output, "KCOV_INVALID"));
  clear_output();
  dump(&traces[0]);
  assert(strstr(output, "KCOV_INVALID") && !strstr(output, "KCOV_BEGIN"));

  // Reset clears all stale fields, including when a PID is reused in a slot.
  fuzz_cov_process_reset(current);
  assert(traces[0].pid == 0 && traces[0].buffer.count == 0 && !traces[0].active);
  assert(fuzz_cov_control(1, 4, 6, 0) == 0);
  current->pid = 12; // PID mismatch is also rejected without a lifecycle hook.
  site_a();
  assert(traces[0].buffer.count == 0);
  fuzz_cov_process_reset(current);
  assert(fuzz_cov_control(1, 5, 6, 0) == 0);
  assert(traces[0].pid == 12 && traces[0].index == 5);
  puts("fuzz_cov: all isolated exporter tests passed");
  return 0;
}
