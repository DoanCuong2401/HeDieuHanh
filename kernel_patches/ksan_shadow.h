#ifndef XV6_KSAN_SHADOW_H
#define XV6_KSAN_SHADOW_H

// Include kernel/types.h first. Linked only into fuzzkernel/bugkernel, where
// kalloc.c and pipe.c are compiled with -DKSAN_SHADOW.
#define KSAN_REDZONE 0xFA

// Page state hooks for valid, page-aligned kalloc()/kfree() addresses.
void ksan_page_alloc(void *pa);
void ksan_page_free(void *pa); // panics on double free or a damaged redzone
// Declare that only the first size bytes of an allocated page are in use. The
// rest becomes a redzone that is verified when the page is freed.
void ksan_object_size(void *pa, uint size);
// action 2 records the free-page count, action 3 compares against it and logs
// one warning if pages are missing. Returns 0, or -1 on misuse.
uint64 ksan_leak_control(int action);

#endif
