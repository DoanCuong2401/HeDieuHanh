import csv
import sys

FIELDS = [
    "total_pages",
    "free_pages",
    "allocated_pages",
    "alloc_count",
    "free_count",
    "peak_allocated",
]

def main():
    if len(sys.argv) != 2:
        print("Usage: python3 check_mem_stats.py stats.csv")
        return 1

    count = 0
    failed = 0

    with open(sys.argv[1], newline="") as f:
        reader = csv.DictReader(f)

        for field in FIELDS:
            if field not in (reader.fieldnames or []):
                print("Missing field:", field)
                return 1

        for index, row in enumerate(reader, 1):
            count += 1

            try:
                s = {k: int(row[k]) for k in FIELDS}

                valid = (
                    all(v >= 0 for v in s.values())
                    and s["total_pages"]
                    == s["free_pages"] + s["allocated_pages"]
                    and s["alloc_count"] - s["free_count"]
                    == s["allocated_pages"]
                    and s["peak_allocated"] >= s["allocated_pages"]
                    and s["peak_allocated"] <= s["total_pages"]
                )

            except (ValueError, TypeError):
                valid = False

            print(
                f"Snapshot {index}: "
                f"{'PASS' if valid else 'FAIL'}"
            )

            if not valid:
                failed += 1

    print(f"Snapshots: {count}")
    print(f"Failed: {failed}")

    return 0 if count > 0 and failed == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
