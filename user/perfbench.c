#include "kernel/types.h"
#include "user/user.h"

#define ROUNDS     5
#define ITERATIONS 1280000000

static volatile uint64 sum;

int
main(void)
{
  printf("===== FIXED COMPUTATION BENCHMARK =====\n");
  printf("Iterations: %d\n", ITERATIONS);

  for (int round = 0; round < ROUNDS; round++) {
    int start = uptime();

    for (int i = 0; i < ITERATIONS; i++)
      sum += i;

    int elapsed = uptime() - start;

    printf("Round %d: ticks=%d\n", round + 1, elapsed);
  }

  printf("BENCHMARK COMPLETED\n");
  exit(0);
}
