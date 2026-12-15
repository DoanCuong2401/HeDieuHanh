# Separate objects/kernel: ordinary make qemu is not coverage-instrumented.
FUZZ_REPLACED = syscall sysproc sysfile printk proc
FUZZ_OBJS = $(filter-out $(addprefix kernel/,$(addsuffix .o,$(FUZZ_REPLACED))) kernel_patches/planted_bugs.o,$(OBJS))
FUZZ_OBJS += $(addprefix kernel_patches/fuzz_,$(addsuffix .o,$(FUZZ_REPLACED)))
FUZZ_OBJS += kernel_patches/fuzz_cov.o
FUZZ_OBJS += kernel_patches/fuzz_planted_bugs.o

# Real scenario execution never enables the intentional kernel fixtures, even
# if a normal-build mask or a previously enabled normal object exists.
kernel_patches/fuzz_planted_bugs.o: kernel_patches/planted_bugs.c
	$(CC) $(CFLAGS) -UPLANTED_BUG_MASK -DPLANTED_BUG_MASK=0 -c -o $@ $<

kernel_patches/fuzz_sysproc.o kernel_patches/fuzz_sysfile.o: CFLAGS += -fsanitize-coverage=trace-pc
kernel_patches/fuzz_syscall.o kernel_patches/fuzz_printk.o kernel_patches/fuzz_proc.o: CFLAGS += -DFUZZ_COVERAGE

kernel_patches/fuzz_%.o: kernel/%.c
	$(CC) $(CFLAGS) -c -o $@ $<

kernel/fuzzkernel: $(FUZZ_OBJS) kernel/kernel.ld
	$(LD) $(LDFLAGS) -T kernel/kernel.ld -o $@ $(FUZZ_OBJS)
	$(OBJDUMP) -t $@ > kernel/fuzzkernel.sym

.PHONY: fuzz-build
fuzz-build: kernel/fuzzkernel user/_fuzzexec user/_init user/_sh mkfs/mkfs
