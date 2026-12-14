#include "types.h"
#include "riscv.h"
#include "defs.h"
#include "sanitizer.h"

void
sanitizer_selftest(void)
{
  char *page = (char *)kalloc();

  if (page == 0) {
    printk("[SAN-TEST] FAIL: Cannot allocate page\n");
    return;
  }

  // T01: Kiểm tra trang có poison hợp lệ
  memset(page, 1, PGSIZE);

  // Giả lập vùng metadata được phép thay đổi
  page[0] = 0x55;

  int result = san_check_poison(page, sizeof(void *));

  if (result == -1)
    printk("[SAN-T01] PASS: Valid poison\n");
  else
    printk("[SAN-T01] FAIL: offset=%d\n", result);

  // T02: Giả lập dữ liệu poison bị thay đổi
  page[100] = 0x63;

  result = san_check_poison(page, sizeof(void *));

  if (result == 100)
    printk("[SAN-T02] PASS: Corruption detected\n");
  else
    printk("[SAN-T02] FAIL: offset=%d\n", result);

  // Khôi phục và giải phóng trang
  page[100] = 1;
  kfree(page);

  printk("[SAN-TEST] Finished\n");
}

void
sanitizer_integration_test(void)
{
  char *page = (char *)kalloc();

  if (page == 0) {
    printk("[SAN-T03] FAIL: Cannot allocate\n");
    return;
  }

  printk("[SAN-T03] Starting integration test\n");

  kfree(page);

  // Thay đổi poison sau khi giải phóng
  ((volatile uchar *)page)[100] = 0x63;

  printk("[DEBUG] page=%p byte100=0x%x\n", (void *)page,
         (uint)((volatile uchar *)page)[100]);

  // Cấp phát lại
  char *new_page = (char *)kalloc();

  printk("[DEBUG] new_page=%p\n", (void *)new_page);

  if (new_page == page)
    printk("[DEBUG] Reallocated same page\n");
  else
    printk("[DEBUG] Different page\n");

  printk("[SAN-T03] FAIL: Corruption not detected\n");
}

void
sanitizer_week4_selftest(void)
{
  int n0, n1, n2;
  char *p, *q, *a, *b;

  // SAN-T04: Test normal free and reallocation
  p = (char *)kalloc();

  if (p == 0) {
    printk("[SAN-T04] FAIL: allocation failed\n");
    return;
  }

  kfree(p);
  q = (char *)kalloc();

  if (q == 0) {
    printk("[SAN-T04] FAIL: reallocation failed\n");
    return;
  }

  if (q == p)
    printk("[SAN-T04] PASS: No false positive\n");
  else
    printk("[SAN-T04] FAIL: unexpected page\n");

  kfree(q);

  // SAN-T05: Test free page counter
  n0 = san_freepage_count();

  p = (char *)kalloc();

  if (p == 0) {
    printk("[SAN-T05] FAIL: allocation failed\n");
    return;
  }

  n1 = san_freepage_count();
  kfree(p);
  n2 = san_freepage_count();

  if (n1 == n0 - 1 && n2 == n0)
    printk("[SAN-T05] PASS: %d -> %d -> %d\n", n0, n1, n2);
  else
    printk("[SAN-T05] FAIL: %d -> %d -> %d\n", n0, n1, n2);

  // SAN-T06: Simulate an outstanding allocation
  n0 = san_freepage_count();

  a = (char *)kalloc();
  b = (char *)kalloc();

  if (a == 0 || b == 0) {
    if (a)
      kfree(a);
    if (b)
      kfree(b);
    printk("[SAN-T06] FAIL: allocation failed\n");
    return;
  }

  // Return only one of the two pages
  kfree(a);
  n1 = san_freepage_count();

  // Restore the remaining page
  kfree(b);
  n2 = san_freepage_count();

  if (n1 == n0 - 1 && n2 == n0)
    printk("[SAN-T06] PASS: Outstanding page detected\n");
  else
    printk("[SAN-T06] FAIL: unexpected free count\n");

  printk("[SAN-WEEK4] Finished\n");
}

void
sanitizer_week7_planted_test(void)
{
  char *page = (char *)kalloc();

  if (page == 0) {
    printk("[SAN-T07] FAIL: Cannot allocate page\n");
    return;
  }

  // Giai phong trang
  kfree(page);

  // SAN-T07: Write-after-free tai byte 200
  ((volatile uchar *)page)[200] = 0xaa;

  int offset = san_check_poison(page, sizeof(void *));

  if (offset == 200)
    printk("[SAN-T07] PASS: Write-after-free detected at offset 200\n");
  else
    printk("[SAN-T07] FAIL: Detected offset=%d\n", offset);

  // Khoi phuc poison
  ((volatile uchar *)page)[200] = 1;

  // SAN-T08: Thay doi nhieu byte sau khi free
  ((volatile uchar *)page)[300] = 0xbb;
  ((volatile uchar *)page)[500] = 0xcc;

  offset = san_check_poison(page, sizeof(void *));

  if (offset == 300)
    printk("[SAN-T08] PASS: First corruption at offset 300\n");
  else
    printk("[SAN-T08] FAIL: Detected offset=%d\n", offset);

  // Khoi phuc poison
  ((volatile uchar *)page)[300] = 1;
  ((volatile uchar *)page)[500] = 1;

  // SAN-T09: Kiem tra false positive
  offset = san_check_poison(page, sizeof(void *));

  if (offset == -1)
    printk("[SAN-T09] PASS: No false positive\n");
  else
    printk("[SAN-T09] FAIL: Unexpected corruption at offset %d\n", offset);

  // SAN-T10: Leak check bang free page counter
  int before = san_freepage_count();

  char *held = (char *)kalloc();

  if (held == 0) {
    printk("[SAN-T10] FAIL: Cannot allocate page\n");
  } else {
    // Gia lap mot trang chua duoc giai phong
    int during = san_freepage_count();

    // Giai phong de khoi phuc trang thai
    kfree(held);
    int after = san_freepage_count();

    if (during == before - 1 && after == before)
      printk("[SAN-T10] PASS: Outstanding allocation tracked and restored\n");
    else
      printk("[SAN-T10] FAIL: %d -> %d -> %d\n", before, during, after);
  }
}
void
sanitizer_mem_accounting_test(void)
{
  struct san_mem_stats before;
  struct san_mem_stats during;
  struct san_mem_stats after;

  char *pages[3];
  int i;
  int ok = 1;

  int free_before;
  int free_during;
  int free_after;

  san_get_mem_stats(&before);
  free_before = san_freepage_count();

  if (before.total_pages != before.free_pages + before.allocated_pages)
    ok = 0;

  if (before.free_pages != (uint64)free_before)
    ok = 0;

  printk("[MEM-ACCOUNTING] Snapshot A: %s\n", ok ? "PASS" : "FAIL");

  if (!ok)
    return;

  // Allocate three real physical pages.
  for (i = 0; i < 3; i++) {
    pages[i] = (char *)kalloc();

    if (pages[i] == 0) {
      for (int j = 0; j < i; j++)
        kfree(pages[j]);

      printk("[MEM-ACCOUNTING] Allocation: FAIL\n");
      return;
    }
  }

  san_get_mem_stats(&during);
  free_during = san_freepage_count();

  ok = 1;

  if (during.total_pages != before.total_pages)
    ok = 0;

  if (during.free_pages + 3 != before.free_pages)
    ok = 0;

  if (during.allocated_pages != before.allocated_pages + 3)
    ok = 0;

  if (during.alloc_count != before.alloc_count + 3)
    ok = 0;

  if (during.free_count != before.free_count)
    ok = 0;

  if (during.free_pages != (uint64)free_during)
    ok = 0;

  if (during.peak_allocated < during.allocated_pages)
    ok = 0;

  printk("[MEM-ACCOUNTING] Allocate 3 pages: %s\n", ok ? "PASS" : "FAIL");

  // Release all three pages.
  for (i = 0; i < 3; i++)
    kfree(pages[i]);

  san_get_mem_stats(&after);
  free_after = san_freepage_count();

  if (after.total_pages != before.total_pages)
    ok = 0;

  if (after.free_pages != before.free_pages)
    ok = 0;

  if (after.allocated_pages != before.allocated_pages)
    ok = 0;

  if (after.alloc_count != before.alloc_count + 3)
    ok = 0;

  if (after.free_count != before.free_count + 3)
    ok = 0;

  if (after.free_pages != (uint64)free_after)
    ok = 0;

  if (after.peak_allocated < during.allocated_pages)
    ok = 0;

  if (after.total_pages != after.free_pages + after.allocated_pages)
    ok = 0;

  printk("[MEM-ACCOUNTING] Release 3 pages: %s\n", ok ? "PASS" : "FAIL");

  printk("[MEM-ACCOUNTING] total=%d free=%d allocated=%d\n",
         (int)after.total_pages, (int)after.free_pages,
         (int)after.allocated_pages);

  printk("[MEM-ACCOUNTING] alloc_count=%d free_count=%d peak=%d\n",
         (int)after.alloc_count, (int)after.free_count,
         (int)after.peak_allocated);

  // Verify resource recovery across repeated allocation cycles.
  struct san_mem_stats cycle_before;
  struct san_mem_stats cycle_after;
  int recovery_ok = 1;

  san_get_mem_stats(&cycle_before);

  for (int round = 0; round < 100; round++) {
    char *page = (char *)kalloc();

    if (page == 0) {
      recovery_ok = 0;
      break;
    }

    kfree(page);

    san_get_mem_stats(&cycle_after);

    if (cycle_after.free_pages != cycle_before.free_pages ||
        cycle_after.allocated_pages != cycle_before.allocated_pages ||
        cycle_after.alloc_count != cycle_before.alloc_count + round + 1 ||
        cycle_after.free_count != cycle_before.free_count + round + 1) {
      recovery_ok = 0;
      break;
    }
  }

  printk("[MEM-RECOVERY] RESULT: %s\n", recovery_ok ? "PASS" : "FAIL");
  if (!recovery_ok)
    ok = 0;

  printk("[MEM-ACCOUNTING] RESULT: %s\n", ok ? "PASS" : "FAIL");
}

void
san_mem_consistency_test(void)
{
  struct san_mem_stats base;
  struct san_mem_stats test;
  int passed = 0;
  int i;
  int expected;
  int actual;

  san_get_mem_stats(&test);

  actual = san_mem_stats_consistent(&test);

  printk("[MEM-CONSISTENCY] MC01: %s\n", actual ? "PASS" : "FAIL");

  passed += actual == 1;

  base.total_pages = 100;
  base.free_pages = 80;
  base.allocated_pages = 20;
  base.alloc_count = 30;
  base.free_count = 10;
  base.peak_allocated = 25;

  for (i = 2; i <= 8; i++) {
    test = base;
    expected = (i == 2);

    switch (i) {
    case 3:
      test.free_pages = 101;
      break;
    case 4:
      test.allocated_pages = 21;
      break;
    case 5:
      test.free_count = 31;
      break;
    case 6:
      test.alloc_count = 31;
      break;
    case 7:
      test.peak_allocated = 19;
      break;
    case 8:
      test.peak_allocated = 101;
      break;
    }

    actual = san_mem_stats_consistent(&test);

    printk("[MEM-CONSISTENCY] MC0%d: %s\n", i,
           actual == expected ? "PASS" : "FAIL");

    passed += actual == expected;
  }

  printk("[MEM-CONSISTENCY] TOTAL: %d/8\n", passed);

  printk("[MEM-CONSISTENCY] RESULT: %s\n", passed == 8 ? "PASS" : "FAIL");
}

// Verify repeated recovery of ordinary user address spaces.
void
san_pagetable_lifecycle_test(void)
{
  struct san_mem_stats before;
  struct san_mem_stats during;
  struct san_mem_stats after;
  pagetable_t pt;
  uint64 size;
  int passed = 0;

  san_get_mem_stats(&before);

  if (!san_mem_stats_consistent(&before)) {
    printk("[MEM-LIFECYCLE] BASELINE: FAIL\n");
    return;
  }

  for (int i = 0; i < 100; i++) {
    pt = uvmcreate();

    if (pt == 0)
      break;

    size = uvmalloc(pt, 0, 8192, PTE_W);

    if (size != 8192) {
      uvmfree(pt, size);
      break;
    }

    san_get_mem_stats(&during);

    uvmfree(pt, size);

    san_get_mem_stats(&after);

    if (!san_mem_stats_consistent(&during) ||
        !san_mem_stats_consistent(&after) ||
        during.allocated_pages <= before.allocated_pages ||
        after.free_pages != before.free_pages ||
        after.allocated_pages != before.allocated_pages)
      break;

    passed++;
  }

  printk("[MEM-LIFECYCLE] CYCLES: %d/100\n", passed);
  printk("[MEM-LIFECYCLE] RESULT: %s\n", passed == 100 ? "PASS" : "FAIL");
}

// Validate memory snapshot comparison using synthetic data.
void
san_mem_compare_test(void)
{
  struct san_mem_stats before = {
    .total_pages = 100,
    .free_pages = 90,
    .allocated_pages = 10,
    .alloc_count = 20,
    .free_count = 10,
    .peak_allocated = 15,
  };

  struct san_mem_stats after;
  int passed = 0;
  int ok;

  after = before;
  ok = san_mem_compare(&before, &after) == SAN_MEM_BALANCED;
  passed += ok;
  printk("[MEM-COMPARE] ML01: %s\n", ok ? "PASS" : "FAIL");

  after = before;
  after.alloc_count += 5;
  after.free_count += 5;
  ok = san_mem_compare(&before, &after) == SAN_MEM_BALANCED;
  passed += ok;
  printk("[MEM-COMPARE] ML02: %s\n", ok ? "PASS" : "FAIL");

  after = before;
  after.free_pages -= 3;
  after.allocated_pages += 3;
  after.alloc_count += 3;
  ok = san_mem_compare(&before, &after) == SAN_MEM_OUTSTANDING;
  passed += ok;
  printk("[MEM-COMPARE] ML03: %s\n", ok ? "PASS" : "FAIL");

  after = before;
  after.free_pages += 2;
  after.allocated_pages -= 2;
  after.free_count += 2;
  ok = san_mem_compare(&before, &after) == SAN_MEM_BASELINE_CHANGED;
  passed += ok;
  printk("[MEM-COMPARE] ML04: %s\n", ok ? "PASS" : "FAIL");

  after = before;
  after.free_pages = 101;
  ok = san_mem_compare(&before, &after) == SAN_MEM_INVALID;
  passed += ok;
  printk("[MEM-COMPARE] ML05: %s\n", ok ? "PASS" : "FAIL");

  after = before;
  after.alloc_count--;
  after.free_count--;
  ok = san_mem_compare(&before, &after) == SAN_MEM_INVALID;
  passed += ok;
  printk("[MEM-COMPARE] ML06: %s\n", ok ? "PASS" : "FAIL");

  after = before;
  after.total_pages++;
  after.free_pages++;
  ok = san_mem_compare(&before, &after) == SAN_MEM_INVALID;
  passed += ok;
  printk("[MEM-COMPARE] ML07: %s\n", ok ? "PASS" : "FAIL");

  ok = san_mem_compare(0, &before) == SAN_MEM_INVALID &&
       san_mem_compare(&before, 0) == SAN_MEM_INVALID;
  passed += ok;
  printk("[MEM-COMPARE] ML08: %s\n", ok ? "PASS" : "FAIL");

  printk("[MEM-COMPARE] TOTAL: %d/8\n", passed);
  printk("[MEM-COMPARE] RESULT: %s\n", passed == 8 ? "PASS" : "FAIL");
}

// Compare actual allocator snapshots during a controlled test.
void
san_mem_live_compare_test(void)
{
  struct san_mem_stats before;
  struct san_mem_stats during;
  struct san_mem_stats after;

  void *pages[3] = {0};
  int allocated = 0;
  int outstanding;
  int balanced;

  san_get_mem_stats(&before);

  for (int i = 0; i < 3; i++) {
    pages[i] = kalloc();

    if (pages[i] == 0)
      break;

    allocated++;
  }

  san_get_mem_stats(&during);

  outstanding = allocated == 3 &&
                san_mem_compare(&before, &during) == SAN_MEM_OUTSTANDING &&
                during.allocated_pages == before.allocated_pages + 3 &&
                during.alloc_count == before.alloc_count + 3 &&
                during.free_count == before.free_count;

  for (int i = 0; i < allocated; i++)
    kfree(pages[i]);

  san_get_mem_stats(&after);

  balanced = allocated == 3 &&
             san_mem_compare(&before, &after) == SAN_MEM_BALANCED &&
             after.alloc_count == before.alloc_count + 3 &&
             after.free_count == before.free_count + 3;

  printk("[MEM-LIVE] Allocated: %d/3\n", allocated);

  printk("[MEM-LIVE] Outstanding detection: %s\n",
         outstanding ? "PASS" : "FAIL");

  printk("[MEM-LIVE] Resource recovery: %s\n", balanced ? "PASS" : "FAIL");

  printk("[MEM-LIVE] RESULT: %s\n", outstanding && balanced ? "PASS" : "FAIL");
}

// Validate physical page inventory during normal allocation.
void
san_page_inventory_test(void)
{
  struct san_page_inventory before = {0};
  struct san_page_inventory during = {0};
  struct san_page_inventory after = {0};

  void *pages[4] = {0};
  int allocated = 0;
  int passed = 0;
  int ok;

  ok = san_get_page_inventory(&before);
  passed += ok;
  printk("[PAGE-INVENTORY] PI01: %s\n", ok ? "PASS" : "FAIL");

  ok =
    before.reserved_pages + before.free_pages + before.allocated_pages == 32768;

  passed += ok;
  printk("[PAGE-INVENTORY] PI02: %s\n", ok ? "PASS" : "FAIL");

  for (int i = 0; i < 4; i++) {
    pages[i] = kalloc();

    if (pages[i] == 0)
      break;

    allocated++;
  }

  ok = allocated == 4;
  passed += ok;

  printk("[PAGE-INVENTORY] PI03: %s\n", ok ? "PASS" : "FAIL");

  ok = san_get_page_inventory(&during);
  passed += ok;

  printk("[PAGE-INVENTORY] PI04: %s\n", ok ? "PASS" : "FAIL");

  ok = allocated == 4 && during.allocated_pages == before.allocated_pages + 4;

  passed += ok;

  printk("[PAGE-INVENTORY] PI05: %s\n", ok ? "PASS" : "FAIL");

  ok = allocated == 4 && before.free_pages == during.free_pages + 4;

  passed += ok;

  printk("[PAGE-INVENTORY] PI06: %s\n", ok ? "PASS" : "FAIL");

  for (int i = 0; i < allocated; i++)
    kfree(pages[i]);

  ok = san_get_page_inventory(&after);
  passed += ok;

  printk("[PAGE-INVENTORY] PI07: %s\n", ok ? "PASS" : "FAIL");

  ok = after.free_pages == before.free_pages &&
       after.allocated_pages == before.allocated_pages &&
       after.reserved_pages == before.reserved_pages;

  passed += ok;

  printk("[PAGE-INVENTORY] PI08: %s\n", ok ? "PASS" : "FAIL");

  ok = san_get_page_inventory(0) == 0;
  passed += ok;

  printk("[PAGE-INVENTORY] PI09: %s\n", ok ? "PASS" : "FAIL");

  printk("[PAGE-INVENTORY] Reserved: %lu\n", after.reserved_pages);

  printk("[PAGE-INVENTORY] Free: %lu\n", after.free_pages);

  printk("[PAGE-INVENTORY] Allocated: %lu\n", after.allocated_pages);

  printk("[PAGE-INVENTORY] TOTAL: %d/9\n", passed);

  printk("[PAGE-INVENTORY] RESULT: %s\n", passed == 9 ? "PASS" : "FAIL");
}

// Validate page classification with controlled allocations.
void
san_page_category_test(void)
{
  struct san_page_category_stats before = {0};
  struct san_page_category_stats during = {0};
  struct san_page_category_stats after = {0};

  void *page;
  int passed = 0;
  int ok;

  ok = san_get_page_category_stats(&before);
  passed += ok;
  printk("[PAGE-CATEGORY] PC01: %s\n", ok ? "PASS" : "FAIL");

  page = kalloc();

  ok = page != 0;
  passed += ok;

  printk("[PAGE-CATEGORY] PC02: %s\n", ok ? "PASS" : "FAIL");

  if (page == 0) {
    printk("[PAGE-CATEGORY] RESULT: FAIL\n");
    return;
  }

  ok = san_page_set_category(page, SAN_PAGE_TEMPORARY);
  passed += ok;

  printk("[PAGE-CATEGORY] PC03: %s\n", ok ? "PASS" : "FAIL");

  ok = san_get_page_category_stats(&during) &&
       during.pages[SAN_PAGE_TEMPORARY] == before.pages[SAN_PAGE_TEMPORARY] + 1;

  passed += ok;

  printk("[PAGE-CATEGORY] PC04: %s\n", ok ? "PASS" : "FAIL");

  ok = san_page_set_category(page, SAN_PAGE_KERNEL) &&
       san_get_page_category_stats(&during) &&
       during.pages[SAN_PAGE_KERNEL] == before.pages[SAN_PAGE_KERNEL] + 1 &&
       during.pages[SAN_PAGE_TEMPORARY] == before.pages[SAN_PAGE_TEMPORARY];

  passed += ok;

  printk("[PAGE-CATEGORY] PC05: %s\n", ok ? "PASS" : "FAIL");

  ok = san_page_set_category(page, SAN_PAGE_CATEGORY_COUNT) == 0;

  passed += ok;

  printk("[PAGE-CATEGORY] PC06: %s\n", ok ? "PASS" : "FAIL");

  kfree(page);

  ok = san_get_page_category_stats(&after);

  passed += ok;

  printk("[PAGE-CATEGORY] PC07: %s\n", ok ? "PASS" : "FAIL");

  ok = 1;

  for (uint i = 0; i < SAN_PAGE_CATEGORY_COUNT; i++) {
    if (before.pages[i] != after.pages[i])
      ok = 0;
  }

  passed += ok;

  printk("[PAGE-CATEGORY] PC08: %s\n", ok ? "PASS" : "FAIL");

  ok = san_get_page_category_stats(0) == 0 &&
       san_page_set_category(0, SAN_PAGE_KERNEL) == 0;

  passed += ok;

  printk("[PAGE-CATEGORY] PC09: %s\n", ok ? "PASS" : "FAIL");

  printk("[PAGE-CATEGORY] TOTAL: %d/9\n", passed);

  printk("[PAGE-CATEGORY] RESULT: %s\n", passed == 9 ? "PASS" : "FAIL");
}
