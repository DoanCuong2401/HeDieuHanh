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
    points = set(map(int, match.group(2).split()))
    recorded = int(match.group(3))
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
