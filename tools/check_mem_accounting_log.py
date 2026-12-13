import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("Usage: check_mem_accounting_log.py FILE")

text = Path(sys.argv[1]).read_text()

required = [
    "[MEM-ACCOUNTING] Snapshot A: PASS",
    "[MEM-ACCOUNTING] Allocate 3 pages: PASS",
    "[MEM-ACCOUNTING] Release 3 pages: PASS",
    "[MEM-ACCOUNTING] RESULT: PASS",
]

for marker in required:
    if marker not in text:
        print("FAIL: Missing:", marker)
        raise SystemExit(1)

memory = re.search(
    r"total=(\d+)\s+free=(\d+)\s+allocated=(\d+)",
    text
)

counters = re.search(
    r"alloc_count=(\d+)\s+free_count=(\d+)\s+peak=(\d+)",
    text
)

if not memory or not counters:
    raise SystemExit("FAIL: Statistics not found")

total, free, allocated = map(int, memory.groups())
alloc_count, free_count, peak = map(int, counters.groups())

checks = {
    "total = free + allocated":
        total == free + allocated,
    "alloc_count - free_count = allocated":
        alloc_count - free_count == allocated,
    "peak >= allocated":
        peak >= allocated,
    "peak <= total":
        peak <= total,
    "all test pages released":
        allocated == 0,
    "allocation count":
        alloc_count == 3,
    "free count":
        free_count == 3,
}

for name, passed in checks.items():
    print(f"{name}: {'PASS' if passed else 'FAIL'}")

if not all(checks.values()):
    raise SystemExit(1)

print("MEMORY ACCOUNTING LOG: PASS")
