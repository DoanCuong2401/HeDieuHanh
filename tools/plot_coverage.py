import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

if len(sys.argv) != 3:
    raise SystemExit(
        "Usage: plot_coverage.py input.csv output.png"
    )

with open(sys.argv[1], newline="") as f:
    rows = list(csv.DictReader(f))

if not rows:
    raise SystemExit("ERROR: Empty CSV")

x = [int(r["testcase"]) for r in rows]
y = [int(r["cumulative_unique"]) for r in rows]
names = [r["name"] for r in rows]

if any(b <= a for a, b in zip(x, x[1:])):
    raise SystemExit("ERROR: Invalid testcase order")

if any(v < 0 for v in y):
    raise SystemExit("ERROR: Negative coverage value")

if any(b < a for a, b in zip(y, y[1:])):
    raise SystemExit("ERROR: Coverage must not decrease")

fig, ax = plt.subplots(figsize=(10, 5.5))

ax.step(
    x,
    y,
    where="post",
    linewidth=2,
    color="#1565C0",
    label="Cumulative coverage",
)

if len(rows) <= 15:
    ax.scatter(x, y, color="#1565C0", s=24)
    ax.set_xticks(x)
    ax.set_xticklabels(names)
else:
    ax.xaxis.set_major_locator(
        MaxNLocator(nbins=10, integer=True)
    )

ax.yaxis.set_major_locator(
    MaxNLocator(integer=True)
)

ax.set_xlabel("Testcase")
ax.set_ylabel("Cumulative unique coverage points")
ax.set_title("Project 26134 - Coverage Growth")
ax.set_ylim(0, max(1, max(y) * 1.15))
ax.grid(alpha=0.25)
ax.legend(loc="lower right")

ax.annotate(
    f"Final coverage: {y[-1]}",
    xy=(x[-1], y[-1]),
    xytext=(-15, 15),
    textcoords="offset points",
    ha="right",
)

fig.tight_layout()

out = Path(sys.argv[2])
out.parent.mkdir(parents=True, exist_ok=True)

fig.savefig(out, dpi=200)
plt.close(fig)

print("Graph saved:", out)
print("Data rows:", len(rows))
print("Final coverage:", y[-1])
