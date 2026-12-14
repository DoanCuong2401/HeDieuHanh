# Project 26134 - Requirements Traceability Matrix

Source baseline: f8b7ad5

## Mandatory requirements

| ID | Requirement | Owner | Status |
|---|---|---|---|
| R01 | Grammar-based syscall sequences | Cuong | PARTIAL |
| R02 | KCOV-like coverage buffer | Minh | IMPLEMENTED |
| R03 | Freed-page poisoning | Dat | IMPLEMENTED |
| R04 | Fuzzer and coverage integration | Cuong / Minh | PARTIAL |
| R05 | Five independent planted bugs | Cuong / Dat | NOT VERIFIED |
| R06 | Minimal reproducers | Cuong | NOT VERIFIED |
| R07 | Full-session coverage growth | Minh / Cuong | VERIFIED |
| R08 | Buggy branch demonstration | Team | NOT VERIFIED |
| R09 | Replay of a discovered bug | Cuong | NOT VERIFIED |

## Optional requirements

| ID | Requirement | Owner | Status |
|---|---|---|---|
| O01 | Memory leak detector | Dat | PARTIAL |
| O02 | Test-case minimizer | Cuong | NOT IMPLEMENTED |

## Verified supporting evidence

### Kernel coverage

- docs/week7-coverage-report.md
- results/coverage/baseline.csv
- results/coverage/coverage-comparison.csv
- results/coverage-validation/unit-tests.log
- results/final-system-regression/coverage-cpu1.log
- results/final-system-regression/coverage-cpu4.log

### Memory sanitizer

- report/week7-report.md
- results/validation/sanitizer-tools.log

### Memory accounting and ownership

- docs/memory-accounting.md
- results/memory-enhancement-summary.csv
- results/memory-leak-validation/summary.csv
- results/memory-ownership/summary.csv
- results/physical-page-ownership/summary.csv

### System integration

- results/acceptance/project-verification.log
- results/final-system-regression/summary.csv
- results/physical-page-ownership/default-cpu1.log
- results/physical-page-ownership/default-cpu4.log

## Remaining acceptance gaps

- Complete grammar implementation evidence.
- Full-session integration evidence.
- Full-session coverage measurements.
- Independently verified bug findings.
- Verified minimal reproducer evidence.
- Verified buggy-branch demonstration.
- Verified discovered-bug replay.

## Acceptance constraints

- Ordinary regression tests are not independent bug findings.
- Synthetic parser tests are not kernel bugs.
- Corpus replay is not discovered-bug replay.
- Baseline coverage is not full-session coverage.
- Passing integration tests do not imply complete acceptance.

## Acceptance summary

Mandatory requirements:

- Implemented: 2/9
- Partial: 3/9
- Not verified: 4/9

The project is functionally integrated but does not yet
have sufficient evidence for complete mandatory acceptance.
