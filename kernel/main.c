#include "types.h"
#include "param.h"
#include "memlayout.h"
#include "riscv.h"
#include "defs.h"
#include "sanitizer.h"

volatile static int started = 0;
#ifdef SAN_W7_TEST
extern void sanitizer_week7_planted_test(void);
#endif

#ifdef SAN_MEM_TEST
extern void sanitizer_mem_accounting_test(void);
#endif

// start() jumps here in supervisor mode on all CPUs.
void
main()
{
  if (cpuid() == 0) {
    consoleinit();
    printkinit();
    printk("\n");
    printk("xv6 kernel is booting\n");
    printk("\n");
    kinit(); // physical page allocator

#ifdef SAN_MEM_TEST
    san_mem_consistency_test();
    san_mem_compare_test();
    san_mem_live_compare_test();
    san_page_inventory_test();
    san_page_category_test();
    sanitizer_mem_accounting_test();
#endif

// Week 3 tests
// sanitizer_selftest();
// sanitizer_integration_test();

// Week 4 tests
// sanitizer_week4_selftest();
#ifdef SAN_W7_TEST
    sanitizer_week7_planted_test();
#endif

    kvminit();          // create kernel page table
    kvminithart();      // turn on paging
    procinit();         // process table
    trapinit();         // trap vectors
    trapinithart();     // install kernel trap vector
    plicinit();         // set up interrupt controller
    plicinithart();     // ask PLIC for device interrupts
    binit();            // buffer cache
    iinit();            // inode table
    fileinit();         // file table
    virtio_disk_init(); // emulated hard disk
#ifdef SAN_MEM_TEST
    san_pagetable_lifecycle_test();
#endif

    userinit(); // first user process

    __atomic_store_n(&started, 1, __ATOMIC_RELEASE);
  } else {
    while (__atomic_load_n(&started, __ATOMIC_ACQUIRE) == 0)
      ;

    printk("hart %d starting\n", cpuid());
    kvminithart();  // turn on paging
    trapinithart(); // install kernel trap vector
    plicinithart(); // ask PLIC for device interrupts
  }

  scheduler();
}
