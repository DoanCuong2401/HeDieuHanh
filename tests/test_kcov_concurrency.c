// Host-thread exercise of real atomic totals and independent process scopes.
// This is not a test of the xv6 scheduler, interrupt delivery or hart migration.
#include <assert.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>

#include "kernel/types.h"
#include "kernel/param.h"
#include "kernel/riscv.h"
#include "kernel/spinlock.h"
#include "kernel/proc.h"
#include "kernel_patches/kcov_san.h"

#define THREADS 4
#define ITERATIONS 128
static __thread struct proc *current;
static struct {
  struct proc process;
  uchar page[KCOV_SAN_PAGE_SIZE];
} workers[THREADS];
static uint warnings;

struct proc *
myproc(void)
{
  return current;
}

int
printk(char *fmt, ...)
{
  (void)fmt;
  __atomic_fetch_add(&warnings, 1, __ATOMIC_RELAXED);
  return 0;
}

void
panic(char *reason)
{
  fprintf(stderr, "unexpected panic: %s\n", reason);
  abort();
}

static void *
worker(void *argument)
{
  uint index = *(uint *)argument;
  current = &workers[index].process;
  current->pid = index + 1;
  for (uint i = 0; i < ITERATIONS; i++) {
    struct kcov_san_task task;
    assert(kcov_san_task_begin(&task, "thread-balanced", i, 0, 0) == 0);
    kcov_san_on_free(workers[index].page);
    kcov_san_on_alloc(workers[index].page, sizeof(void *));
    kcov_san_resource_alloc(KCOV_SAN_RESOURCES);
    kcov_san_resource_free(KCOV_SAN_RESOURCES);
    assert(task.counts[KCOV_SAN_PAGES].allocated == 1);
    assert(task.counts[KCOV_SAN_PAGES].freed == 1);
    assert(kcov_san_task_end(&task) == 0);
  }
  assert(current->san_task == 0);
  return 0;
}

int
main(void)
{
  pthread_t threads[THREADS];
  uint indices[THREADS];
  for (uint i = 0; i < THREADS; i++) {
    indices[i] = i;
    assert(pthread_create(&threads[i], 0, worker, &indices[i]) == 0);
  }
  for (uint i = 0; i < THREADS; i++)
    assert(pthread_join(threads[i], 0) == 0);
  struct kcov_san_stats stats;
  kcov_san_get_stats(&stats);
  assert(stats.allocations == THREADS * ITERATIONS);
  assert(stats.frees == THREADS * ITERATIONS);
  assert(warnings == 0);
  puts("kcov_san: host concurrency/accounting tests passed (512 alloc/free pairs)");
  return 0;
}
