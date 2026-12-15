// Binary scenario executor. The parent reports real wait() status even when
// the worker closes console FDs, shrinks its stack, faults, or kills itself.
#include "kernel/types.h"
#include "kernel/stat.h"
#include "kernel/fcntl.h"
#include "user/user.h"
#include "kernel_patches/fuzz_cov.h"

#define MAX_INPUT 131072
static uchar input[MAX_INPUT];
static uchar buffer[65536];

// Little-endian, naturally aligned 32-byte wire header, followed by text_len
// raw bytes (path or write payload). Integer args retain their low 64 bits;
// syscall stubs/kernel argint then apply the actual xv6 32-bit int ABI.
struct operation {
  uint code;
  uint text_len;
  uint64 a;
  uint64 b;
  uint64 c;
};

static long
control(int action, int index, int code, uint64 result)
{
  register uint64 a0 asm("a0") = action;
  register uint64 a1 asm("a1") = index;
  register uint64 a2 asm("a2") = code;
  register uint64 a3 asm("a3") = result;
  register uint64 a7 asm("a7") = FUZZ_CTL_SYSCALL;
  asm volatile("ecall" : "+r"(a0) : "r"(a1), "r"(a2), "r"(a3), "r"(a7) : "memory");
  return a0;
}

static void
execute(uint count, int size)
{
  uint offset = 8;
  for (uint i = 0; i < count; i++) {
    struct operation op;
    if (offset + sizeof(op) > size)
      exit(2);
    memmove(&op, input + offset, sizeof(op));
    offset += sizeof(op);
    if (op.text_len >= sizeof(buffer) || op.text_len > size - offset)
      exit(2);
    memset(buffer, 0, sizeof(buffer));
    memmove(buffer, input + offset, op.text_len);
    offset += op.text_len;
    int fds[2];
    long result = -1;
    if (control(1, i, op.code, 0) != 0)
      exit(3);
    switch (op.code) {
    case 1: result = open((char *)buffer, op.a); break;
    case 2: result = read(op.a, buffer, op.b); break;
    case 3: result = write(op.a, buffer, op.b); break;
    case 4: result = close(op.a); break;
    case 5: result = pipe(fds); break;
    case 6:
      result = fork();
      // Parent-only scenario semantics: children do not replay the suffix.
      if (result == 0)
        exit(0);
      break;
    case 7: result = kill(op.a); break;
    case 8: result = (long)sbrk(op.a); break;
    default: exit(2);
    }
    if (control(0, i, op.code, result) != 0)
      exit(3);
    if (op.code == 6 && result > 0)
      wait(0);
  }
  exit(0);
}

int
main(int argc, char **argv)
{
  if (argc != 2)
    exit(2);
  int fd = open(argv[1], O_RDONLY);
  if (fd < 0)
    exit(2);
  int size = 0, n;
  while (size < MAX_INPUT && (n = read(fd, input + size, MAX_INPUT - size)) > 0)
    size += n;
  close(fd); // fd 3 is free before the scenario, just as grammar assumes.
  if (size < 8 || memcmp(input, "XFU1", 4) != 0)
    exit(2);
  uint count;
  memmove(&count, input + 4, 4);
  int worker = fork();
  if (worker == 0)
    execute(count, size);
  int status = -1;
  if (worker < 0 || wait(&status) != worker)
    status = 4;
  printf("\nFUZZ_DONE status=%d\n", status);
  exit(status);
}
