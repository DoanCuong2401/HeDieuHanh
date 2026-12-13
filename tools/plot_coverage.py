import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

if len(sys.argv) != 3:
    raise SystemExit(
        "Usage: plot_coverage.py input.csv output.png"
    )

with open(sys.argv[1], newline="") as f:
    rows = list(csv.DictReader(f))

x = [int(r["testcase"]) for r in rows]
y = [int(r["cumulative_unique"]) for r in rows]
names = [r["name"] for r in rows]

plt.figure(figsize=(9, 5))
plt.plot(x, y, marker="o", linewidth=2)
plt.xticks(x, names)
plt.xlabel("Testcase")
plt.ylabel("Cumulative unique coverage points")
plt.title("Project 26134 - Coverage Growth")
plt.grid(alpha=0.3)
plt.tight_layout()

out = Path(sys.argv[2])
out.parent.mkdir(parents=True, exist_ok=True)

plt.savefig(out, dpi=200)
print("Graph saved:", out)
