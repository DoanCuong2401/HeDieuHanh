import re
import sys
from pathlib import Path

PATTERN = re.compile(
    r"\[PROC-VM-STATS\] pid=(\d+) "
    r"current=(\d+) peak=(\d+) "
    r"grow=(\d+) shrink=(\d+)"
)


def validate(path):
    text = Path(path).read_text()

    records = [
        tuple(map(int, match.groups()))
        for match in PATTERN.finditer(text)
    ]

    # This log is expected to contain one parent
    # and four workers from an isolated memlifecycle run.
    records.sort(key=lambda record: record[0])

    if len(records) != 5:
        print("Expected exactly five process records")
        return False

    if len({record[0] for record in records}) != 5:
        print("Duplicate process IDs")
        return False

    parent = records[0]
    workers = records[1:]

    failed = 0

    for pid, current, peak, grow, shrink in records:
        if current > peak:
            print(f"PID={pid}: invalid peak statistics")
            failed += 1

    pid, current, peak, grow, shrink = parent

    print(
        f"PARENT PID={pid} "
        f"grow={grow} shrink={shrink} "
        f"peak_delta={peak-current} INFO"
    )

    passed = 0

    for pid, current, peak, grow, shrink in workers:
        ok = (
            grow == 20
            and shrink == 20
            and peak - current == 65536
        )

        passed += int(ok)

        print(
            f"WORKER PID={pid} "
            f"grow={grow} shrink={shrink} "
            f"peak_delta={peak-current} "
            f"{'PASS' if ok else 'FAIL'}"
        )

    if "[PROC-MEM] RESULT: PASS" not in text:
        failed += 1

    if "consistency=FAIL" in text:
        failed += 1

    ok = passed == 4 and failed == 0

    print(f"Workers: {passed}/4")
    print("RESULT:", "PASS" if ok else "FAIL")

    return ok


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: check_proc_mem_stats.py LOG")
        sys.exit(1)

    sys.exit(0 if validate(sys.argv[1]) else 1)
