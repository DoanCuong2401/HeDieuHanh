// Physical memory allocator, for user processes,
// kernel stacks, page-table pages,
// and pipe buffers. Allocates whole 4096-byte pages.

#include "types.h"
#include "param.h"
#include "memlayout.h"
#include "spinlock.h"
#include "riscv.h"
#include "defs.h"

#include "sanitizer.h"

void freerange(void *pa_start, void *pa_end);

extern char end[]; // first address after kernel.
                   // defined by kernel.ld.

struct run {
  struct run *next;
};

// Physical page accounting metadata.
#define SAN_PAGE_COUNT ((PHYSTOP - KERNBASE) / PGSIZE)

enum san_page_state {
  SAN_PAGE_RESERVED = 0,
  SAN_PAGE_FREE,
  SAN_PAGE_ALLOCATED,
};

struct san_page_metadata {
  uint state;
  uint category;
  int owner_pid;
};

static struct san_page_metadata san_pages[SAN_PAGE_COUNT];

static uint
san_page_index(void *pa)
{
  return ((uint64)pa - KERNBASE) / PGSIZE;
}

struct {
  struct spinlock lock;
  struct run *freelist;
  struct san_mem_stats stats;
  int initialized;
} kmem;

void
kinit()
{
  initlock(&kmem.lock, "kmem");
  freerange(end, (void *)PHYSTOP);

  acquire(&kmem.lock);
  kmem.initialized = 1;
  release(&kmem.lock);
}

void
freerange(void *pa_start, void *pa_end)
{
  char *p;
  p = (char *)PGROUNDUP((uint64)pa_start);
  for (; p + PGSIZE <= (char *)pa_end; p += PGSIZE)
    kfree(p);
}

// Free the page of physical memory pointed at by pa,
// which normally should have been returned by a
// call to kalloc().  (The exception is when
// initializing the allocator; see kinit above.)
void
kfree(void *pa)
{
  struct run *r;

  if (((uint64)pa % PGSIZE) != 0 || (char *)pa < end || (uint64)pa >= PHYSTOP)
    panic("kfree");

  // Fill with junk to catch dangling refs.
  memset(pa, 1, PGSIZE);

  r = (struct run *)pa;

  acquire(&kmem.lock);
  r->next = kmem.freelist;
  kmem.freelist = r;

  san_pages[san_page_index(pa)].state = SAN_PAGE_FREE;
  san_pages[san_page_index(pa)].category = 0;
  san_pages[san_page_index(pa)].owner_pid = 0;

  kmem.stats.free_pages++;

  if (kmem.initialized) {
    kmem.stats.free_count++;
    kmem.stats.allocated_pages--;
  } else {
    kmem.stats.total_pages++;
  }

  release(&kmem.lock);
}

// Allocate one 4096-byte page of physical memory.
// Returns a pointer that the kernel can use.
// Returns 0 if the memory cannot be allocated.
void *
kalloc(void)
{
  struct run *r;

  acquire(&kmem.lock);

  r = kmem.freelist;

  if (r) {
    kmem.freelist = r->next;

    san_pages[san_page_index(r)].state = SAN_PAGE_ALLOCATED;
    san_pages[san_page_index(r)].category = 0;
    san_pages[san_page_index(r)].owner_pid = 0;

    kmem.stats.free_pages--;
    kmem.stats.allocated_pages++;
    kmem.stats.alloc_count++;

    if (kmem.stats.allocated_pages > kmem.stats.peak_allocated)
      kmem.stats.peak_allocated = kmem.stats.allocated_pages;
  }

  release(&kmem.lock);

  if (r) {
    int offset = san_check_poison((void *)r, sizeof(struct run));

    if (offset >= 0) {
      uchar actual = ((uchar *)r)[offset];

      san_report_corruption((void *)r, offset, (uint)actual);
    }

    memset((char *)r, 5, PGSIZE);
  }

  return (void *)r;
}

// Count free physical pages in the Free List
int
san_freepage_count(void)
{
  int count = 0;
  struct run *r;

  acquire(&kmem.lock);

  for (r = kmem.freelist; r != 0; r = r->next) {
    count++;
  }

  release(&kmem.lock);

  return count;
}

// Obtain a consistent memory statistics snapshot.
void
san_get_mem_stats(struct san_mem_stats *out)
{
  if (out == 0)
    return;

  acquire(&kmem.lock);
  *out = kmem.stats;
  release(&kmem.lock);
}

// Check consistency of a memory accounting snapshot.
int
san_mem_stats_consistent(const struct san_mem_stats *s)
{
  if (s == 0)
    return 0;

  if (s->free_pages > s->total_pages)
    return 0;

  if (s->allocated_pages != s->total_pages - s->free_pages)
    return 0;

  if (s->free_count > s->alloc_count)
    return 0;

  if (s->allocated_pages != s->alloc_count - s->free_count)
    return 0;

  if (s->peak_allocated < s->allocated_pages)
    return 0;

  if (s->peak_allocated > s->total_pages)
    return 0;

  return 1;
}

// Compare two consistent memory accounting snapshots.
int
san_mem_compare(const struct san_mem_stats *before,
                const struct san_mem_stats *after)
{
  uint64 allocations;
  uint64 releases;

  if (!san_mem_stats_consistent(before) || !san_mem_stats_consistent(after))
    return SAN_MEM_INVALID;

  if (before->total_pages != after->total_pages ||
      after->alloc_count < before->alloc_count ||
      after->free_count < before->free_count ||
      after->peak_allocated < before->peak_allocated)
    return SAN_MEM_INVALID;

  allocations = after->alloc_count - before->alloc_count;
  releases = after->free_count - before->free_count;

  if (after->allocated_pages > before->allocated_pages)
    return SAN_MEM_OUTSTANDING;

  if (after->allocated_pages < before->allocated_pages)
    return SAN_MEM_BASELINE_CHANGED;

  if (allocations != releases || after->free_pages != before->free_pages)
    return SAN_MEM_INVALID;

  return SAN_MEM_BALANCED;
}

// Obtain a consistent inventory of physical page states.
int
san_get_page_inventory(struct san_page_inventory *out)
{
  int valid = 1;

  if (out == 0)
    return 0;

  acquire(&kmem.lock);

  out->reserved_pages = 0;
  out->free_pages = 0;
  out->allocated_pages = 0;

  for (uint i = 0; i < SAN_PAGE_COUNT; i++) {
    switch (san_pages[i].state) {
    case SAN_PAGE_RESERVED:
      out->reserved_pages++;
      break;
    case SAN_PAGE_FREE:
      out->free_pages++;
      break;
    case SAN_PAGE_ALLOCATED:
      out->allocated_pages++;
      break;
    default:
      valid = 0;
      break;
    }
  }

  if (out->free_pages != kmem.stats.free_pages ||
      out->allocated_pages != kmem.stats.allocated_pages ||
      out->free_pages + out->allocated_pages != kmem.stats.total_pages ||
      out->reserved_pages + out->free_pages + out->allocated_pages !=
        SAN_PAGE_COUNT)
    valid = 0;

  release(&kmem.lock);

  return valid;
}

// Classify a page that is currently allocated.
int
san_page_set_category(void *pa, uint category)
{
  uint index;
  int ok = 0;

  if (pa == 0 || (uint64)pa < PGROUNDUP((uint64)end) || (uint64)pa >= PHYSTOP ||
      (uint64)pa % PGSIZE != 0 || category >= SAN_PAGE_CATEGORY_COUNT)
    return 0;

  index = san_page_index(pa);

  acquire(&kmem.lock);

  if (san_pages[index].state == SAN_PAGE_ALLOCATED) {
    san_pages[index].category = category;
    ok = 1;
  }

  release(&kmem.lock);

  return ok;
}

// Count allocated pages by resource category.
int
san_get_page_category_stats(struct san_page_category_stats *out)
{
  uint64 total = 0;
  int valid = 1;

  if (out == 0)
    return 0;

  acquire(&kmem.lock);

  for (uint i = 0; i < SAN_PAGE_CATEGORY_COUNT; i++)
    out->pages[i] = 0;

  for (uint i = 0; i < SAN_PAGE_COUNT; i++) {
    if (san_pages[i].state != SAN_PAGE_ALLOCATED)
      continue;

    uint category = san_pages[i].category;

    if (category >= SAN_PAGE_CATEGORY_COUNT) {
      valid = 0;
      continue;
    }

    out->pages[category]++;
    total++;
  }

  if (total != kmem.stats.allocated_pages)
    valid = 0;

  release(&kmem.lock);

  return valid;
}

// Associate an allocated page with an explicit owner.
int
san_page_set_owner(void *pa, int pid)
{
  uint index;
  int ok = 0;

  if (pa == 0 || (uint64)pa < PGROUNDUP((uint64)end) || (uint64)pa >= PHYSTOP ||
      (uint64)pa % PGSIZE != 0 || pid < 0)
    return 0;

  index = san_page_index(pa);

  acquire(&kmem.lock);

  if (san_pages[index].state == SAN_PAGE_ALLOCATED) {
    san_pages[index].owner_pid = pid;
    ok = 1;
  }

  release(&kmem.lock);

  return ok;
}

// Count allocated pages associated with an explicit owner.
int
san_get_page_owner_stats(int pid, struct san_page_owner_stats *out)
{
  int valid = 1;

  if (pid < 0 || out == 0)
    return 0;

  acquire(&kmem.lock);

  out->total_pages = 0;

  for (uint i = 0; i < SAN_PAGE_CATEGORY_COUNT; i++)
    out->pages[i] = 0;

  for (uint i = 0; i < SAN_PAGE_COUNT; i++) {
    if (san_pages[i].state != SAN_PAGE_ALLOCATED ||
        san_pages[i].owner_pid != pid)
      continue;

    uint category = san_pages[i].category;

    if (category >= SAN_PAGE_CATEGORY_COUNT) {
      valid = 0;
      continue;
    }

    out->total_pages++;
    out->pages[category]++;
  }

  release(&kmem.lock);

  return valid;
}

// Read ownership information for an allocated page.
int
san_page_get_owner(void *pa)
{
  uint index;
  int owner = -1;

  if (pa == 0 || (uint64)pa < PGROUNDUP((uint64)end) || (uint64)pa >= PHYSTOP ||
      (uint64)pa % PGSIZE != 0)
    return -1;

  index = san_page_index(pa);

  acquire(&kmem.lock);

  if (san_pages[index].state == SAN_PAGE_ALLOCATED)
    owner = san_pages[index].owner_pid;

  release(&kmem.lock);

  return owner;
}
