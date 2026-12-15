# Separate objects/kernel: ordinary make qemu is not coverage-instrumented.
FUZZ_REPLACED = syscall sysproc sysfile printk proc kalloc pipe
FUZZ_OBJS = $(filter-out $(addprefix kernel/,$(addsuffix .o,$(FUZZ_REPLACED))) kernel_patches/planted_bugs.o,$(OBJS))
FUZZ_OBJS += $(addprefix kernel_patches/fuzz_,$(addsuffix .o,$(FUZZ_REPLACED)))
FUZZ_OBJS += kernel_patches/fuzz_cov.o kernel_patches/ksan_shadow.o
FUZZ_OBJS += kernel_patches/fuzz_planted_bugs.o

# Real scenario execution never enables the intentional kernel fixtures, even
# if a normal-build mask or a previously enabled normal object exists.
kernel_patches/fuzz_planted_bugs.o: kernel_patches/planted_bugs.c
	$(CC) $(CFLAGS) -UPLANTED_BUG_MASK -DPLANTED_BUG_MASK=0 -c -o $@ $<

kernel_patches/fuzz_sysproc.o kernel_patches/fuzz_sysfile.o: CFLAGS += -fsanitize-coverage=trace-pc
kernel_patches/fuzz_syscall.o kernel_patches/fuzz_printk.o kernel_patches/fuzz_proc.o: CFLAGS += -DFUZZ_COVERAGE
kernel_patches/fuzz_kalloc.o kernel_patches/fuzz_pipe.o: CFLAGS += -DKSAN_SHADOW

kernel_patches/fuzz_%.o: kernel/%.c
	$(CC) $(CFLAGS) -c -o $@ $<

kernel/fuzzkernel: $(FUZZ_OBJS) kernel/kernel.ld
	$(LD) $(LDFLAGS) -T kernel/kernel.ld -o $@ $(FUZZ_OBJS)
	$(OBJDUMP) -t $@ > kernel/fuzzkernel.sym

FUZZ_USER = user/_fuzzexec user/_init user/_sh mkfs/mkfs

.PHONY: fuzz-build bug-build
fuzz-build: kernel/fuzzkernel $(FUZZ_USER)

# Deliberately defective kernel for evaluating the fuzzer, see
# kernel_patches/kbugs.h. The mask is part of every file name, so a build with
# one mask can neither be mistaken for nor leak into another kernel.
KBUG_MASK ?= 31
KBUG_FILES = pipe fs file sysfile
KBUG_PREFIX = kernel_patches/kbug$(KBUG_MASK)_
KBUG_KERNEL = kernel/bugkernel-$(KBUG_MASK)
KBUG_OBJS = $(filter-out $(foreach f,$(KBUG_FILES),kernel/$(f).o kernel_patches/fuzz_$(f).o),$(FUZZ_OBJS))
KBUG_OBJS += $(addprefix $(KBUG_PREFIX),$(addsuffix .o,$(KBUG_FILES)))

$(KBUG_PREFIX)sysfile.o: CFLAGS += -fsanitize-coverage=trace-pc
$(KBUG_PREFIX)%.o: kernel/%.c
	$(CC) $(CFLAGS) -DKSAN_SHADOW -DKBUG_MASK=$(KBUG_MASK) -c -o $@ $<

$(KBUG_KERNEL): $(KBUG_OBJS) kernel/kernel.ld
	$(LD) $(LDFLAGS) -T kernel/kernel.ld -o $@ $(KBUG_OBJS)

bug-build: $(KBUG_KERNEL) $(FUZZ_USER)
