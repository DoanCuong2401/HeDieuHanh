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
#endif
