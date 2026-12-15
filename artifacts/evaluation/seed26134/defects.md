| ID | Defect | Guest diagnostic | Found at iteration | Operations | Replay | On control kernel |
| --- | --- | --- | --- | --- | --- | --- |
| KB1 | use-after-free (write after kfree), kernel/pipe.c | `panic: kcov_san: page integrity failure` | 79 | 22 -> 4 | 3/3 | absent |
| KB2 | heap buffer overflow, kernel/pipe.c | `panic: ksan: heap buffer overflow` | 3 | 19 -> 3 | 3/3 | absent |
| KB3 | double free, kernel/pipe.c | `panic: ksan: double free` | 1 | 21 -> 3 | 3/3 | absent |
| KB4 | integer overflow in read length, kernel/file.c + kernel/fs.c | `panic: log_write outside of trans` | 111 | 19 -> 3 | 3/3 | absent |
| KB5 | page leak on error return, kernel/sysfile.c | `kcov_san: WARNING page leak after scenario outstanding=3` | 4 | 20 -> 1 | 3/3 | absent |
