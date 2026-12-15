#include "kernel/types.h"
#include "kernel/param.h"
#include "kernel/memlayout.h"
#include "kernel/riscv.h"
#include "kernel/spinlock.h"
#include "kernel/proc.h"
#include "kernel/defs.h"
#include "kcov_san.h"
#include "ksan_shadow.h"

// The host harness substitutes its own arena for physical memory.
#ifndef KSAN_BASE
#define KSAN_BASE KERNBASE
#endif

#define KSAN_PAGES ((PHYSTOP - KERNBASE) / KCOV_SAN_PAGE_SIZE)

enum { UNKNOWN, ALLOCATED, FREED };

// One entry per physical page. The page's owner is its only writer.
static uchar state[KSAN_PAGES];
static ushort object_size[KSAN_PAGES]; // 0: the whole page is in use

static uint64 free_baseline;
static int have_baseline;

static uint64
index_of(void *pa)
{
  uint64 index = ((uint64)pa - (uint64)KSAN_BASE) / KCOV_SAN_PAGE_SIZE;
  if ((uint64)pa < (uint64)KSAN_BASE || index >= KSAN_PAGES)
    panic("ksan: address outside shadow");
  return index;
}

void
ksan_page_alloc(void *pa)
{
  uint64 i = index_of(pa);
  state[i] = ALLOCATED;
  object_size[i] = 0;
}

void
ksan_object_size(void *pa, uint size)
{
  if (size == 0 || size >= KCOV_SAN_PAGE_SIZE)
    return;
  object_size[index_of(pa)] = size;
  memset((uchar *)pa + size, KSAN_REDZONE, KCOV_SAN_PAGE_SIZE - size);
}

void
ksan_page_free(void *pa)
{
  uint64 i = index_of(pa);
  const uchar *bytes = pa;

  if (state[i] == FREED) {
    printk("ksan: double free page=%p\n", pa);
    panic("ksan: double free");
  }
  if (object_size[i] != 0) {
    for (uint offset = object_size[i]; offset < KCOV_SAN_PAGE_SIZE; offset++) {
      if (bytes[offset] != KSAN_REDZONE) {
        printk("ksan: redzone modified page=%p object_size=%u offset=%u\n", pa,
               (uint)object_size[i], offset);
        panic("ksan: heap buffer overflow");
      }
    }
  }
  state[i] = FREED;
  object_size[i] = 0;
}

static uint64
free_pages(void)
{
  struct kcov_san_stats stats;
  kcov_san_get_stats(&stats);
  return stats.frees - stats.allocations;
}

// The executor brackets its worker's whole life (fork .. wait) with this pair,
// so everything the worker legitimately owned has been reclaimed at the check.
// Meaningful on one hart with no other running processes, as in Xv6Runner.
uint64
ksan_leak_control(int action)
{
  struct proc *p = myproc();

  if (p == 0 || strncmp(p->name, "fuzzexec", sizeof(p->name)) != 0)
    return -1;
  if (action == 2) {
    free_baseline = free_pages();
    have_baseline = 1;
    return 0;
  }
  if (action != 3 || !have_baseline)
    return -1;
  have_baseline = 0;
  uint64 now = free_pages();
  if (now < free_baseline)
    printk("\nkcov_san: WARNING page leak after scenario outstanding=%lu\n",
           free_baseline - now);
  return 0;
}
