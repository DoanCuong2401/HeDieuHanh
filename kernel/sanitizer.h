#ifndef SANITIZER_H
#define SANITIZER_H

int san_check_poison(void *page, uint metadata_bytes);

void san_report_corruption(void *page, int offset, uint actual)
  __attribute__((noreturn));

void sanitizer_selftest(void);
void sanitizer_integration_test(void);
int san_freepage_count(void);

struct san_mem_stats {
  uint64 total_pages;
  uint64 free_pages;
  uint64 allocated_pages;
  uint64 alloc_count;
  uint64 free_count;
  uint64 peak_allocated;
};

void san_get_mem_stats(struct san_mem_stats *out);
void san_mem_consistency_test(void);
void san_mem_compare_test(void);
void san_mem_live_compare_test(void);
void san_page_inventory_test(void);
void san_page_category_test(void);
void san_pagetable_lifecycle_test(void);
int san_mem_stats_consistent(const struct san_mem_stats *s);

enum san_mem_compare_result {
  SAN_MEM_BALANCED = 0,
  SAN_MEM_OUTSTANDING = 1,
  SAN_MEM_BASELINE_CHANGED = 2,
  SAN_MEM_INVALID = -1,
};

int san_mem_compare(const struct san_mem_stats *before,
                    const struct san_mem_stats *after);

void sanitizer_week4_selftest(void);

struct san_page_inventory {
  uint64 reserved_pages;
  uint64 free_pages;
  uint64 allocated_pages;
};

int san_get_page_inventory(struct san_page_inventory *out);

enum san_page_category {
  SAN_PAGE_UNCLASSIFIED = 0,
  SAN_PAGE_KERNEL,
  SAN_PAGE_USER,
  SAN_PAGE_PAGETABLE,
  SAN_PAGE_TRAPFRAME,
  SAN_PAGE_COVERAGE,
  SAN_PAGE_TEMPORARY,
  SAN_PAGE_CATEGORY_COUNT,
};

struct san_page_category_stats {
  uint64 pages[SAN_PAGE_CATEGORY_COUNT];
};

int san_page_set_category(void *pa, uint category);

int san_get_page_category_stats(struct san_page_category_stats *out);

struct san_page_owner_stats {
  uint64 total_pages;
  uint64 pages[SAN_PAGE_CATEGORY_COUNT];
};

int san_page_set_owner(void *pa, int pid);
int san_page_get_owner(void *pa);

int san_get_page_owner_stats(int pid, struct san_page_owner_stats *out);

#endif
