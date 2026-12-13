# Project 26134 - Final Technical Acceptance

## Stable baseline

- Commit: 7e4a164
- Tag: v0.9-stable-integration
- Pull Request: #19
- Linux CI: PASS
- macOS CI: PASS

## Mandatory requirements

| Requirement | Status |
|---|---|
| Grammar-based syscall sequences | PARTIAL |
| KCOV-like coverage buffer | IMPLEMENTED |
| Freed-page poisoning | IMPLEMENTED |
| Fuzzer and coverage integration | PARTIAL |
| Five independently discovered planted bugs | NOT VERIFIED |
| Minimal reproducers | NOT VERIFIED |
| Full-session coverage growth | PARTIAL |
| Buggy branch demonstration | NOT VERIFIED |
| Replay of a discovered bug | NOT VERIFIED |

## Optional requirements

| Requirement | Status |
|---|---|
| Memory leak detector | PARTIAL |
| Test-case minimizer | NOT IMPLEMENTED |

## Evidence rules

- Use actual experimental logs.
- Record source commit and test configuration.
- Do not count ordinary regression tests as discovered bugs.
- Do not count synthetic parser tests as kernel bugs.
- Distinguish sanitizer self-tests from fuzzer discoveries.
- Distinguish corpus replay from bug replay.
- Do not fabricate coverage growth data.
