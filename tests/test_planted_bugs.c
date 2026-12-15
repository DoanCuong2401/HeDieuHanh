// Host fault harness: real sanitizer, simulated one-page allocator, caught
// panic. Compile with the same PLANTED_BUG_MASK for this file and the module.
#include <assert.h>
#include <setjmp.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "kernel/types.h"
#include "kernel/param.h"
#include "kernel/riscv.h"
#include "kernel/spinlock.h"
#include "kernel/proc.h"
#include "kernel_patches/kcov_san.h"
#include "kernel_patches/planted_bugs.h"

#ifndef PLANTED_BUG_MASK
#define PLANTED_BUG_MASK 0
#endif

static struct {
  uint64 before;
  uchar bytes[KCOV_SAN_PAGE_SIZE];
  uint64 after;
} arena;
static struct proc process;
static int available, alloc_calls, free_calls, irq_depth, expect_panic;
static char output[4096];
static jmp_buf panic_env;

struct proc *
myproc(void)
{
  return &process;
}

void
push_off(void)
{
  irq_depth++;
}

void
pop_off(void)
{
  assert(irq_depth > 0);
  irq_depth--;
}

void *
kalloc(void)
{
  alloc_calls++;
  if (!available)
    return 0;
  kcov_san_on_alloc(arena.bytes, sizeof(void *));
  available = 0;
  memset(arena.bytes, 5, sizeof(arena.bytes));
  return arena.bytes;
}

void
kfree(void *ptr)
{
  assert(ptr == arena.bytes);
  // Deliberately accept duplicate calls, recording them without creating
  // a real free-list cycle in the host. Case 3 must call this twice.
  free_calls++;
  kcov_san_on_free(ptr);
  available = 1;
}

int
printk(char *fmt, ...)
{
  va_list args;
  uint used = strlen(output);
  va_start(args, fmt);
  int n = vsnprintf(output + used, sizeof(output) - used, fmt, args);
  va_end(args);
  assert(n >= 0 && (uint)n < sizeof(output) - used);
  return n;
}

void
panic(char *reason)
{
  (void)reason;
  assert(expect_panic);
  longjmp(panic_env, 1);
}

static void
reset(void)
{
  assert(process.san_task == 0);
  memset(arena.bytes, KCOV_SAN_POISON, sizeof(arena.bytes));
  arena.before = arena.after = 0x123456789abcdef0UL;
  available = 1;
  alloc_calls = free_calls = irq_depth = expect_panic = 0;
  output[0] = 0;
  process.pid = 123;
}

static void
fault(int selector, uint64 arg1, uint64 arg2, const char *message)
{
  reset();
  expect_panic = 1;
  if (setjmp(panic_env) == 0) {
    trigger_planted_bug(selector, arg1, arg2);
    assert(0 && "fault should panic");
  }
  expect_panic = 0;
  assert(strstr(output, message));
  assert(arena.before == 0x123456789abcdef0UL);
  assert(arena.after == arena.before);
}

int
main(void)
{
  reset();
  trigger_planted_bug(-1, 0, 0);
  trigger_planted_bug(6, 0, 0);
  assert(alloc_calls == 0 && strstr(output, "invalid selector"));
  if (PLANTED_BUG_MASK == 0) {
    for (int i = 1; i <= 5; i++) {
      reset();
      trigger_planted_bug(i, ~(uint64)0, ~(uint64)0);
      assert(alloc_calls == 0 && free_calls == 0);
      assert(strstr(output, "disabled"));
    }
    puts("planted_bugs: disabled mode passed");
    return 0;
  }
  assert(PLANTED_BUG_MASK == 31); // This run exercises all five cases.

  fault(1, KCOV_SAN_PAGE_SIZE - sizeof(void *) - 1, KCOV_SAN_POISON,
        "freed page modified");
  assert(free_calls == 1 && alloc_calls == 2);
  assert(arena.bytes[KCOV_SAN_PAGE_SIZE - 1] != KCOV_SAN_POISON);
  fault(2, 65, 0x42, "planted temporary buffer overflow");
  assert(arena.bytes[63] == 0x42 && arena.bytes[64] == 0x42);
  fault(2, ~(uint64)0, 0x42, "sampled=4096");
  fault(3, 0, 0x42, "planted double free executed");
  assert(alloc_calls == 1 && free_calls == 2 && irq_depth == 1);
  fault(4, 0x8000000000000001UL, 2, "planted allocation size overflow");
  assert(strstr(output, "bytes=2 wrapped=1"));

  reset();
  trigger_planted_bug(2, 64, 0x42);
  assert(alloc_calls == 1 && free_calls == 1 && irq_depth == 0);
  reset();
  trigger_planted_bug(4, 2, 8);
  assert(alloc_calls == 1 && free_calls == 1);
  reset();
  trigger_planted_bug(4, ~(uint64)0, 2);
  assert(alloc_calls == 0 && strstr(output, "wrapped=1"));
  reset();
  trigger_planted_bug(5, 1, 0x42);
  assert(alloc_calls == 1 && free_calls == 0 && process.san_task == 0);
  assert(strstr(output, "WARNING resource imbalance task=planted-leak pid=123"));
  assert(strstr(output, "kind=pages allocated=1 freed=0"));
  reset();
  trigger_planted_bug(5, 0, 0x42);
  assert(alloc_calls == 1 && free_calls == 1 && !strstr(output, "WARNING"));
  reset();
  available = 0;
  trigger_planted_bug(5, 1, 0);
  assert(free_calls == 0 && process.san_task == 0);
  assert(!strstr(output, "WARNING"));
  puts("planted_bugs: all fault and control tests passed");
  return 0;
}
