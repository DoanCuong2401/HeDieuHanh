import csv
import sys

def main():
    if len(sys.argv) != 2:
        print("Usage: check_mem_recovery.py stats.csv")
        return 1

    with open(sys.argv[1], newline="") as f:
        rows = list(csv.DictReader(f))

    if len(rows) < 2:
        print("FAIL: insufficient snapshots")
        return 1

    try:
        before = rows[0]
        after = rows[-1]

        allocated_before = int(before["allocated_pages"])
        allocated_after = int(after["allocated_pages"])

        free_before = int(before["free_pages"])
        free_after = int(after["free_pages"])

        total_before = int(before["total_pages"])
        total_after = int(after["total_pages"])

        delta = allocated_after - allocated_before

    except (KeyError, ValueError, TypeError):
        print("FAIL: invalid statistics")
        return 1

    print("Allocated before:", allocated_before)
    print("Allocated after:", allocated_after)
    print("Free before:", free_before)
    print("Free after:", free_after)
    print("Outstanding page delta:", delta)

    valid = (
        delta == 0
        and free_before == free_after
        and total_before == total_after
    )

    print("MEMORY RECOVERY:", "PASS" if valid else "FAIL")

    return 0 if valid else 1

if __name__ == "__main__":
    sys.exit(main())
