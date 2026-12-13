# Project 26134 - Validation Evidence

## Coverage regression

- coverage-cpu1.log
- coverage-cpu4.log

Both CPU configurations passed the expanded coverage
regression suite before the final formatting commit 844fdf1.

## Normal kernel regression

- normal-usertests-cpu1.log

Source commit: fe8b7d7
Configuration: SAN_W6_TEST=0, SAN_W7_TEST=0, CPUS=1
Result: ALL TESTS PASSED.

## Sanitizer reporting tools

- sanitizer-tools.log

Source commit: fe8b7d7
Result: 7 unit tests passed.

## Limitations

These logs demonstrate regression stability and reporting
tool correctness.

They do not demonstrate five independently discovered bugs,
full-session coverage growth, or a complete memory leak detector.

## Crash recovery regression

- crash-regression-cpu1.log

Source commit: 42320e0
Configuration: CPUS=1
Result: PASS

Validated filesystem log recovery, orphaned file recovery,
and orphaned directory recovery.

## Source formatting

Tool: clang-format 22.1.8
Result: PASS
Scope: kernel, user and mkfs C source and header files.
