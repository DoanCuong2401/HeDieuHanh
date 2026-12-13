import csv
import re
import sys
from pathlib import Path

if len(sys.argv) != 3:
    raise SystemExit(
        "Usage: coverage_baseline.py input.log output.csv"
    )

source = Path(sys.argv[1])
destination = Path(sys.argv[2])

text = source.read_text()

seen = set()
rows = [(0, "start", 0, 0, 0)]
index = 0

pattern = re.compile(
    r"^(file|file-repeat|pipe):"
    r".*?points:\s*([\d ]+),"
    r"\s*recorded=(\d+)"
    r"\s+unique=(\d+)"
    r"\s+overflow=(\d+)"
    r"\s+\[PASS\]",
    re.MULTILINE,
)

for match in pattern.finditer(text):
    name = match.group(1)
    raw_points = list(map(int, match.group(2).split()))
    points = set(raw_points)

    recorded = int(match.group(3))
    unique = int(match.group(4))
    overflow = int(match.group(5))

    expected_names = ("file", "file-repeat", "pipe")

    if name != expected_names[index]:
        raise SystemExit("ERROR: Invalid baseline testcase order")

    if recorded != len(raw_points):
        raise SystemExit("ERROR: Recorded count mismatch")

    if unique != len(points):
        raise SystemExit("ERROR: Unique count mismatch")

    if overflow != 0:
        raise SystemExit("ERROR: Coverage buffer overflow")

    if any(p < 0 or p >= 1024 for p in raw_points):
        raise SystemExit("ERROR: Invalid coverage point ID")

    new = points - seen
    seen.update(points)

    index += 1

    rows.append((
        index,
        name,
        recorded,
        len(new),
        len(seen),
    ))

    if index == 3:
        break

if index != 3:
    raise SystemExit("Incomplete baseline suite")

destination.parent.mkdir(
    parents=True, exist_ok=True
)

with destination.open("w", newline="") as f:
    writer = csv.writer(f)

    writer.writerow([
        "testcase",
        "name",
        "recorded",
        "new_unique",
        "cumulative_unique",
    ])

    writer.writerows(rows)

print("CSV:", destination)
print("Total unique coverage points:", len(seen))
