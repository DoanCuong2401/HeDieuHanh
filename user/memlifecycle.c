#include "kernel/types.h"
#include "user/user.h"

#define WORKERS   4
#define PAGES     16
#define PAGE_SIZE 4096
#define ROUNDS    20

static void
worker(void)
{
  int bytes = PAGES * PAGE_SIZE;
  char *p;

  for (int r = 0; r < ROUNDS; r++) {
    p = sbrk(bytes);

    if (p == (char *)-1)
      exit(1);

    for (int i = 0; i < PAGES; i++)
      p[i * PAGE_SIZE] = (char)(i + 1);

    for (int i = 0; i < PAGES; i++) {
      if (p[i * PAGE_SIZE] != (char)(i + 1))
        exit(1);
    }

    if (sbrk(-bytes) == (char *)-1)
      exit(1);
  }

  exit(0);
}

int
main(void)
{
  int created = 0;
  int passed = 0;
  int status;
  int pid;

  for (int i = 0; i < WORKERS; i++) {
    pid = fork();

    if (pid < 0)
      break;

    if (pid == 0)
      worker();

    created++;
  }

  for (int i = 0; i < created; i++) {
    if (wait(&status) > 0 && status == 0)
      passed++;
  }

  printf("[PROC-MEM] Workers: %d/%d\n", passed, WORKERS);
  printf("[PROC-MEM] Rounds per worker: %d\n", ROUNDS);

  if (passed == WORKERS) {
    printf("[PROC-MEM] RESULT: PASS\n");
    exit(0);
  }

  printf("[PROC-MEM] RESULT: FAIL\n");
  exit(1);
}
