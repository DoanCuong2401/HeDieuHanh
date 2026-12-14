import re
import sys
from pathlib import Path

BEFORE = re.compile(
    r"\[OWNER-BEFORE\] pid=(\d+) "
    r"total=(\d+) user=(\d+) pagetable=(\d+) "
    r"trapframe=(\d+) coverage=(\d+) "
    r"valid=(PASS|FAIL)"
)

AFTER = re.compile(
    r"\[OWNER-AFTER\] pid=(\d+) "
    r"total=(\d+) result=(PASS|FAIL)"
)


def validate(path):
    text = Path(path).read_text()

    before = {}
    after = {}
    failures = 0

    totals = {
        "user": 0,
        "pagetable": 0,
        "trapframe": 0,
        "coverage": 0,
    }

    for match in BEFORE.finditer(text):
        values = match.groups()
        pid = int(values[0])

        if pid in before:
            print(f"Duplicate BEFORE PID={pid}")
            failures += 1

        before[pid] = values[1:]

    for match in AFTER.finditer(text):
        pid, total, result = match.groups()
        pid = int(pid)

        if pid in after:
            print(f"Duplicate AFTER PID={pid}")
            failures += 1

        after[pid] = (int(total), result)

    if set(before) != set(after):
        print("Unmatched process records")
        failures += 1

    if len(before) != 9 or len(after) != 9:
        print("Expected nine process cleanup records")
        failures += 1

    passed = 0

    for pid in sorted(before):
        values = before[pid]

        total, user, pagetable, trapframe, coverage = map(
            int, values[:5]
        )

        valid = values[5]

        remaining, result = after.get(
            pid, (-1, "FAIL")
        )

        ok = (
            valid == "PASS"
            and result == "PASS"
            and total == user + pagetable + trapframe + coverage
            and total > 0
            and user > 0
            and pagetable > 0
            and trapframe == 1
            and remaining == 0
        )

        if ok:
            passed += 1

            totals["user"] += user
            totals["pagetable"] += pagetable
            totals["trapframe"] += trapframe
            totals["coverage"] += coverage

        print(
            f"PID={pid} "
            f"before={total} "
            f"after={remaining} "
            f"{'PASS' if ok else 'FAIL'}"
        )

    if text.count("[OWNER-BEFORE]") != len(before):
        failures += 1

    if text.count("[OWNER-AFTER]") != len(after):
        failures += 1

    expected_markers = (
        "[PROC-MEM] RESULT: PASS",
        "ALL COVERAGE CHILD TESTS PASSED",
        "FILE INTEGRITY TEST: PASS",
        "suite: snapshots=3/3 recorded=16 unique=5 overflow=0 [PASS]",
    )

    for marker in expected_markers:
        if marker not in text:
            print("Missing expected result:", marker)
            failures += 1

    print("User pages:", totals["user"])
    print("Page-table pages:", totals["pagetable"])
    print("Trapframe pages:", totals["trapframe"])
    print("Coverage pages:", totals["coverage"])
    print("Total recovered pages:", sum(totals.values()))

    ok = (
        passed == 9
        and failures == 0
        and totals["coverage"] > 0
    )

    print(f"Processes: {passed}/9")
    print("RESULT:", "PASS" if ok else "FAIL")

    return ok


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: check_page_ownership.py LOG")
        sys.exit(1)

    sys.exit(0 if validate(sys.argv[1]) else 1)
