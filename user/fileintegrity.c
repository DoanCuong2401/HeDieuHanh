#include "kernel/types.h"
#include "kernel/fcntl.h"
#include "user/user.h"

static char expected[] = "XV6 file integrity test";
static char actual[sizeof(expected)];

int
main(void)
{
  int fd;
  int size = sizeof(expected);
  int written, received;

  unlink("integrity.tmp");

  fd = open("integrity.tmp", O_CREATE | O_RDWR);
  if (fd < 0)
    exit(1);

  written = write(fd, expected, size);
  close(fd);

  fd = open("integrity.tmp", O_RDONLY);
  if (fd < 0) {
    unlink("integrity.tmp");
    exit(1);
  }

  received = read(fd, actual, size);

  close(fd);
  unlink("integrity.tmp");

  printf("Written bytes: %d\n", written);
  printf("Received bytes: %d\n", received);

  if (written != size || received != size) {
    printf("FILE LENGTH: FAIL\n");
    exit(1);
  }

  printf("FILE LENGTH: PASS\n");

  if (memcmp(expected, actual, size) != 0) {
    printf("FILE CONTENT: FAIL\n");
    exit(1);
  }

  printf("FILE CONTENT: PASS\n");
  printf("FILE INTEGRITY TEST: PASS\n");
  exit(0);
}
