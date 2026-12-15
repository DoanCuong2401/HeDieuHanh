#ifndef XV6_FUZZ_COV_H
#define XV6_FUZZ_COV_H

// Private syscall, available ONLY in kernel/fuzzkernel, not the normal kernel.
#define FUZZ_CTL_SYSCALL 64
uint64 fuzz_cov_control(int action, int index, int code, uint64 result);
void fuzz_cov_panic_dump(void);

#endif
