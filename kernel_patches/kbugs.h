#ifndef XV6_KBUGS_H
#define XV6_KBUGS_H

// Planted defects in REAL syscall paths, for evaluating the fuzzer (R05).
// KBUG_MASK is only ever set for the separate kernel/bugkernel-<mask> binary
// (make bug-build KBUG_MASK=31). In kernel/kernel and kernel/fuzzkernel every
// KBUG(n) is the constant 0, so the compiler drops the defective code.
//
//  bit  id   file            defect
//   0   KB1  pipe.c          use-after-free: write to a pipe after kfree
//   1   KB2  pipe.c          heap overflow: unclamped bulk copy into data[]
//   2   KB3  pipe.c          double free: pipe closed with unread data
//   3   KB4  file.c, fs.c    integer overflow: negative read length accepted
//   4   KB5  sysfile.c       memory leak: missing kfree on an error return
#ifndef KBUG_MASK
#define KBUG_MASK 0
#endif

#define KBUG(n) ((KBUG_MASK >> ((n) - 1)) & 1)

#endif
