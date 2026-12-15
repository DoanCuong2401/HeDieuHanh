#include "kernel/types.h"
#include "kernel/riscv.h"
#include "kernel/defs.h"
#include "kcov_san.h"
#include "planted_bugs.h"

#ifndef PLANTED_BUG_MASK
#define PLANTED_BUG_MASK 0
#endif

// Test-only fault injection, never invoked automatically or exposed as a new
// syscall. Include planted_bugs.h in a temporary kernel test/syscall hook.
// Enable ONE mask bit, force recompilation, then link/boot with one CPU:
//   make -B kernel_patches/planted_bugs.o PLANTED_BUG_MASK=0x01
//   make qemu CPUS=1
// Disable again with the same first command using PLANTED_BUG_MASK=0.
// Changing a make variable alone does not invalidate an existing object file.
// Run in process context after kinit(), one invocation at a time. In particular
// cases 1 and 3 require CPUS=1 so another hart cannot reuse the freed page.
// Reboot QEMU after a panic, double free, or deliberate leak. Do not run these
// destructive cases in the normal test-xv6.py regression run.
//
// selector | arg1                         | arg2
//    1     | payload offset (wrapped)     | byte to write (not poison)
//    2     | requested length (e.g. 65)    | fill byte
//    3     | unused                       | page marker byte
//    4     | count (e.g. 0x8000000000000001) | element size (e.g. 2)
//    5     | nonzero: leak; zero: cleanup | page marker byte
//
// Cases 2 and 4 model the bug within a single allocated page, then explicitly
// report/panic before an uncontrolled access. Case 3 explicitly reports after
// the second free: the current poison checker is NOT a double-free detector.
void
trigger_planted_bug(int selector, uint64 arg1, uint64 arg2)
{
  uchar *page;
  const uint payload = sizeof(void *); // Do not overwrite the free-list link.

  if (selector < 1 || selector > 5) {
    printk("planted_bug: invalid selector=%d\n", selector);
    return;
  }
  if ((PLANTED_BUG_MASK & (1U << (selector - 1))) == 0) {
    printk("planted_bug: selector=%d disabled\n", selector);
    return;
  }
  printk("planted_bug: selector=%d arg1=%lu arg2=%lu\n", selector, arg1, arg2);

  switch (selector) {
  case 1: {
    // Use-after-free: retain an alias, observe poison, then corrupt it. Keep
    // local interrupts off across free/reuse; CPUS=1 excludes other harts.
    uint offset = payload + arg1 % (KCOV_SAN_PAGE_SIZE - payload);
    uchar value = (uchar)arg2;
    if (value == KCOV_SAN_POISON)
      value ^= 0xff; // Ensure the poison checker can see the changed byte.
    page = kalloc();
    if (page == 0)
      break;
    push_off();
    kfree(page);
    volatile uchar *stale = page;
    uchar observed = stale[offset];
    stale[offset] = value; // Intentional write through a freed-page alias.
    printk("planted_bug: UAF page=%p offset=%u poison=%x wrote=%x\n",
           page, offset, (uint)observed, (uint)value);
    page = kalloc(); // Existing integrity checker should panic on this reuse.
    pop_off();
    if (page)
      kfree(page);
    return;
  }
  case 2: {
    // Logical temporary buffer: only the first 64 bytes are valid. The rest
    // of the page is a guard, so the test cannot smash the kernel stack.
    const uint capacity = 64;
    page = kalloc();
    if (page == 0)
      break;
    uchar value = (uchar)arg2;
    memset(page, value ^ 0xff, KCOV_SAN_PAGE_SIZE);
    uint length = arg1 > KCOV_SAN_PAGE_SIZE ? KCOV_SAN_PAGE_SIZE : arg1;
    volatile uchar *temporary = page;
    for (uint i = 0; i < length; i++)
      temporary[i] = value; // Intentionally omits the logical capacity check.
    if (arg1 > capacity) {
      printk("planted_bug: buffer capacity=%u requested=%lu sampled=%u\n",
             capacity, arg1, length);
      kcov_san_report("planted temporary buffer overflow", page, capacity);
    }
    kfree(page);
    return;
  }
  case 3:
    // Double free of the SAME page, not a guessed/raw caller-supplied address.
    // The first free replaces the marker with poison. The second free may
    // create a free-list cycle, so stop immediately instead of allocating again.
    page = kalloc();
    if (page == 0)
      break;
    page[payload] = (uchar)arg2;
    push_off();
    kfree(page);
    printk("planted_bug: double free page=%p poison=%x\n", page,
           (uint)((volatile uchar *)page)[payload]);
    kfree(page); // Intentional duplicate release.
    kcov_san_report("planted double free executed", page, payload);

  case 4: {
    // Unsigned 64-bit multiplication wraps by definition (no signed UB).
    // A size-based allocator would now see the wrapped, too-small request.
    uint64 bytes = arg1 * arg2; // Intentional unchecked size calculation.
    int wrapped = arg2 != 0 && arg1 > ~(uint64)0 / arg2;
    printk("planted_bug: count=%lu elem_size=%lu bytes=%lu wrapped=%d\n",
           arg1, arg2, bytes, wrapped);
    // xv6 kalloc has no size argument: model small requests with one page.
    // No enormous loop/copy or multi-page allocation follows the bad size.
    if (bytes > KCOV_SAN_PAGE_SIZE) {
      printk("planted_bug: size model limited to one page; no allocation\n");
      return;
    }
    if (!wrapped && bytes == 0)
      return;
    page = kalloc();
    if (page == 0)
      break;
    if (wrapped)
      kcov_san_report("planted allocation size overflow", page, 0);
    kfree(page);
    return;
  }
  case 5: {
    // Early-return leak. Zero expected page delta means the missing kfree
    // produces a detailed warning, but does not panic. arg1=0 is the control.
    struct kcov_san_task task;
    if (kcov_san_task_begin(&task, "planted-leak", 5, 0, 0) < 0) {
      printk("planted_bug: leak test needs process context and no active scope\n");
      return;
    }
    page = kalloc();
    if (page == 0) {
      kcov_san_task_end(&task);
      break;
    }
    page[0] = (uchar)arg2;
    if (arg1 != 0) {
      printk("planted_bug: deliberately leaked page=%p\n", page);
      kcov_san_task_end(&task); // Diagnostic bookkeeping, NOT resource cleanup.
      return; // Intentional missing kfree(page).
    }
    kfree(page);
    kcov_san_task_end(&task);
    return;
  }
  }
  printk("planted_bug: page allocation failed; no fault injected\n");
}
