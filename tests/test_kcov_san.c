// Host-side checks, including the panic path, without hanging a kernel.
/* gcc -std=gnu99 -Wall -Wextra -Werror -fno-builtin -I.
   tests/test_kcov_san.c kernel_patches/kcov_san.c -o /tmp/test-kcov-san */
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

static uchar page[KCOV_SAN_PAGE_SIZE];
static jmp_buf panic_env;
static char report[512];
static char *panic_reason;
static struct proc *current_proc;

struct proc *
myproc(void)
{
  return current_proc;
}

static void
test_resource_scopes(void)
{
  static struct proc first, second;
  struct kcov_san_task a, b, nested;

  assert(kcov_san_task_begin(&a, "no-process", 0, 0, 0) == -1);
  kcov_san_resource_alloc(KCOV_SAN_RESOURCES); // No active scope: ignored.
  first.pid = 10;
  second.pid = 20;
  current_proc = &first;
  assert(kcov_san_task_begin(&a, "balanced", 42, 0, 0) == 0);
  assert(kcov_san_task_begin(&nested, "nested", 43, 0, 0) == -1);
  assert(first.san_task == &a);
  // Exercise the automatic page hooks, not just generic resource events.
  kcov_san_on_free(page);
  kcov_san_on_alloc(page, sizeof(void *));
  kcov_san_resource_alloc(KCOV_SAN_RESOURCES);

  current_proc = &second; // Simulate sleep/migration and another process.
  assert(kcov_san_task_end(&a) == -1);
  assert(kcov_san_task_begin(&b, "retained", 44, 1, -1) == 0);
  kcov_san_resource_alloc(KCOV_SAN_PAGES);
  kcov_san_resource_free(KCOV_SAN_RESOURCES);
  report[0] = 0;
  assert(kcov_san_task_end(&b) == 0);
  assert(report[0] == 0 && second.san_task == 0);

  current_proc = &first;
  kcov_san_resource_free(KCOV_SAN_RESOURCES);
  kcov_san_resource_alloc((enum kcov_san_resource)-1);
  kcov_san_resource_free(KCOV_SAN_RESOURCE_KINDS);
  assert(a.counts[KCOV_SAN_PAGES].allocated == 1);
  assert(a.counts[KCOV_SAN_PAGES].freed == 1);
  assert(a.counts[KCOV_SAN_RESOURCES].allocated == 1);
  assert(a.counts[KCOV_SAN_RESOURCES].freed == 1);
  assert(kcov_san_task_end(&a) == 0 && report[0] == 0);
  assert(kcov_san_task_end(&a) == -1); // No duplicate report.

  assert(kcov_san_task_begin(&a, "leak-test", 45, 0, 0) == 0);
  kcov_san_on_alloc(page, sizeof(void *));
  assert(kcov_san_task_end(&a) == 1);
  assert(first.san_task == 0);
  assert(strstr(report, "WARNING resource imbalance task=leak-test pid=10 id=45"));
  assert(strstr(report, "kind=pages allocated=1 freed=0 expected_delta=0"));
  assert(strstr(report, "outstanding=1 excess_frees=0"));

  assert(kcov_san_task_begin(&a, "over-release", 46, 0, 0) == 0);
  kcov_san_resource_free(KCOV_SAN_RESOURCES);
  assert(kcov_san_task_end(&a) == 1);
  assert(strstr(report, "kind=resources allocated=0 freed=1"));
  assert(strstr(report, "outstanding=0 excess_frees=1"));

  // Handle LONG_MIN expectations without signed negation overflow.
  assert(kcov_san_task_begin(&a, "negative-budget", 47, 0, (-0x7fffffffffffffffL - 1)) == 0);
  a.counts[KCOV_SAN_RESOURCES].freed = 1UL << 63;
  report[0] = 0;
  assert(kcov_san_task_end(&a) == 0 && report[0] == 0);
  current_proc = 0;
}

static void
test_pc_buffer(void)
{
  static struct {
    uint64 before;
    struct kcov_san_buffer buffer;
    uint64 after;
  } guarded;
  struct kcov_san_buffer *buffer = &guarded.buffer;

  memset(&guarded, 0xa5, sizeof(guarded));
  uint64 canary = guarded.before;
  kcov_san_init(buffer);
  assert(buffer->count == 0);
  // Zero is a valid PC value, including as the first entry.
  kcov_san_record_pc(buffer, 0);
  kcov_san_record_pc(buffer, 0);
  assert(buffer->count == 1 && buffer->pcs[0] == 0);
  kcov_san_record_pc(buffer, 0x80000002);
  kcov_san_record_pc(buffer, 0);
  assert(buffer->count == 3); // Non-consecutive repeats are retained.
  assert(buffer->pcs[1] == 0x80000002 && buffer->pcs[2] == 0);

  kcov_san_reset(buffer);
  assert(buffer->count == 0);
  for (uint64 i = 0; i < KCOV_SAN_PC_CAPACITY + 10; i++)
    kcov_san_record_pc(buffer, 0x80000000UL + 2 * i);
  assert(buffer->count == KCOV_SAN_PC_CAPACITY);
  for (uint64 i = 0; i < buffer->count; i++)
    assert(buffer->pcs[i] == 0x80000000UL + 2 * i);
  assert(guarded.before == canary && guarded.after == canary);

  // Even an invalid oversized count must not lead to out-of-bounds access.
  buffer->count = ~(uint64)0;
  kcov_san_record_pc(buffer, 123);
  assert(buffer->count == ~(uint64)0);
  assert(guarded.before == canary && guarded.after == canary);
  kcov_san_reset(buffer);
  kcov_san_record_pc(buffer, 0x123456789abcdef0UL);
  assert(buffer->count == 1 && buffer->pcs[0] == 0x123456789abcdef0UL);
}

int
printk(char *fmt, ...)
{
  va_list args;
  va_start(args, fmt);
  int n = vsnprintf(report, sizeof(report), fmt, args);
  va_end(args);
  return n;
}

void
panic(char *reason)
{
  panic_reason = reason;
  longjmp(panic_env, 1);
}

static void
expect_corruption(uint offset)
{
  char expected[40];
  struct kcov_san_stats stats;

  page[offset] = 0;
  if (setjmp(panic_env) == 0) {
    kcov_san_on_alloc(page, sizeof(void *));
    assert(0 && "corruption must panic");
  }
  assert(strcmp(panic_reason, "kcov_san: page integrity failure") == 0);
  assert(strstr(report, "freed page modified"));
  snprintf(expected, sizeof(expected), "offset=%u ", offset);
  assert(strstr(report, expected));
  snprintf(expected, sizeof(expected), "address=%p ", (void *)(page + offset));
  assert(strstr(report, expected));
  kcov_san_get_stats(&stats);
  assert(stats.allocations == 1 && stats.frees == 1);
  page[offset] = KCOV_SAN_POISON;
}

int
main(void)
{
  struct kcov_san_stats stats;

  test_pc_buffer();
  kcov_san_get_stats(&stats);
  assert(stats.allocations == 0 && stats.frees == 0);
  assert(kcov_san_scan(0, 0) == -1);
  assert(kcov_san_scan(page, sizeof(page)) == -1);
  // Check first-match semantics at every position, including the last byte.
  for (uint i = 0; i < sizeof(page); i++) {
    page[i] = KCOV_SAN_POISON;
    assert(kcov_san_scan(page, sizeof(page)) == i);
    assert(kcov_san_scan(page, i) == -1);
    page[i] = 0;
  }

  kcov_san_on_free(page);
  for (uint i = 0; i < sizeof(page); i++)
    assert(page[i] == KCOV_SAN_POISON);
  // Simulate the free-list link overwriting only the metadata prefix.
  memset(page, 0, sizeof(void *));
  kcov_san_on_alloc(page, sizeof(void *));
  kcov_san_get_stats(&stats);
  assert(stats.allocations == 1 && stats.frees == 1);
  expect_corruption(sizeof(void *));
  expect_corruption(sizeof(page) / 2);
  expect_corruption(sizeof(page) - 1);
  if (setjmp(panic_env) == 0) {
    kcov_san_on_alloc(page, KCOV_SAN_PAGE_SIZE + 1);
    assert(0 && "invalid metadata size must panic");
  }
  assert(strstr(report, "invalid metadata size"));
  test_resource_scopes();
  puts("kcov_san: all tests passed");
  return 0;
}
