// Host test for the page-state, redzone and leak checks. Panics are caught
// with longjmp; "physical" pages come from a private arena.
#include <assert.h>
#include <setjmp.h>
#include <stdarg.h>
#include <stdio.h>

#include "kernel/types.h"
#include "kernel/param.h"
#include "kernel/riscv.h"
#include "kernel/spinlock.h"
#include "kernel/proc.h"
#include "kernel_patches/kcov_san.h"
#include "kernel_patches/ksan_shadow.h"

extern int strcmp(const char *, const char *);
extern char *strstr(const char *, const char *);

unsigned char arena[4 * KCOV_SAN_PAGE_SIZE]
  __attribute__((aligned(KCOV_SAN_PAGE_SIZE)));
static struct proc worker = { .name = "fuzzexec", .pid = 4 };
static struct proc *current = &worker;
static jmp_buf trap;
static const char *reason;
static char output[4096];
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
panic(char *message)
{
  reason = message;
  longjmp(trap, 1);
}

static const char *
free_page(void *page)
{
  reason = "";
  if (setjmp(trap) == 0)
    ksan_page_free(page);
  return reason;
}

int
main(void)
{
  uchar *page = arena + KCOV_SAN_PAGE_SIZE;

  // Boot-time free, then the normal allocate/free cycle.
  assert(strcmp(free_page(page), "") == 0);
  ksan_page_alloc(page);
  assert(strcmp(free_page(page), "") == 0);
  assert(strcmp(free_page(page), "ksan: double free") == 0);

  // A write inside the object is fine; first and last redzone bytes are not.
  uint offsets[] = { 99, 100, KCOV_SAN_PAGE_SIZE - 1 };
  for (int i = 0; i < 3; i++) {
    ksan_page_alloc(page);
    ksan_object_size(page, 100);
    page[offsets[i]] = 1;
    assert(strcmp(free_page(page), i == 0 ? "" : "ksan: heap buffer overflow") == 0);
  }
  assert(strstr(output, "object_size=100 offset=4095"));

  // Reallocation forgets the old object size.
  ksan_page_alloc(page);
  page[200] = 1;
  assert(strcmp(free_page(page), "") == 0);

  // Leak check: misuse, balanced, leaking.
  used = 0;
  output[0] = 0;
  assert(ksan_leak_control(3) == ~(uint64)0); // no baseline
  kcov_san_on_free(page);
  assert(ksan_leak_control(2) == 0);
  kcov_san_on_alloc(page, 8);
  kcov_san_on_free(page);
  assert(ksan_leak_control(3) == 0);
  assert(used == 0);
  assert(ksan_leak_control(2) == 0);
  kcov_san_on_alloc(page, 8);
  assert(ksan_leak_control(3) == 0);
  assert(strstr(output, "kcov_san: WARNING page leak after scenario outstanding=1\n"));
  current = 0;
  assert(ksan_leak_control(2) == ~(uint64)0);
  printf("ksan_shadow: all tests passed\n");
  return 0;
}
