import csv
import sys
from pathlib import Path


def validate(path):
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        raise ValueError("Empty CSV")

    previous = 0
    total_recorded = 0

    for index, row in enumerate(rows):
        testcase = int(row["testcase"])
        recorded = int(row["recorded"])
        new = int(row["new_unique"])
        cumulative = int(row["cumulative_unique"])

        if testcase != index:
            raise ValueError("Invalid testcase sequence")

        if min(recorded, new, cumulative) < 0:
            raise ValueError("Negative counter")

        if cumulative < previous:
            raise ValueError("Coverage decreased")

        if cumulative != previous + new:
            raise ValueError("Invalid cumulative counter")

        if new > recorded:
            raise ValueError("Invalid new coverage count")

        if index == 0 and any((recorded, new, cumulative)):
            raise ValueError("Invalid initial snapshot")

        previous = cumulative
        total_recorded += recorded

    print("FILE:", path)
    print("TESTCASES:", len(rows) - 1)
    print("TOTAL RECORDS:", total_recorded)
    print("FINAL UNIQUE:", previous)
    print("RESULT: PASS")


if __name__ == "__main__":
    try:
        validate(Path(sys.argv[1]))
    except (ValueError, KeyError, OSError, IndexError) as exc:
        print("RESULT: FAIL")
        print(exc)
        sys.exit(1)
