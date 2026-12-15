#ifndef XV6_PLANTED_BUGS_H
#define XV6_PLANTED_BUGS_H

// Include kernel/types.h first. Selectors are 1..5, mask bits are 0..4.
#define PLANTED_BUG_UAF         (1U << 0)
#define PLANTED_BUG_BUFFER      (1U << 1)
#define PLANTED_BUG_DOUBLE_FREE (1U << 2)
#define PLANTED_BUG_SIZE_WRAP   (1U << 3)
#define PLANTED_BUG_LEAK        (1U << 4)

void trigger_planted_bug(int selector, uint64 arg1, uint64 arg2);

#endif
