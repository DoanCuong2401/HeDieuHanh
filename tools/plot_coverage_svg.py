import csv
import sys
from pathlib import Path
from xml.sax.saxutils import escape

if len(sys.argv) != 3:
    raise SystemExit("Usage: plot_coverage_svg.py input.csv output.svg")

with open(sys.argv[1], newline="") as f:
    rows = list(csv.DictReader(f))

if not rows:
    raise SystemExit("ERROR: Empty coverage data")

names = [r["name"] for r in rows]
values = [int(r["cumulative_unique"]) for r in rows]

if any(b < a for a, b in zip(values, values[1:])):
    raise SystemExit("ERROR: Coverage decreased")

W, H = 900, 500
left, right, top, bottom = 85, 35, 65, 100
plot_w = W - left - right
plot_h = H - top - bottom

maximum = max(5, max(values))
ymax = ((maximum + 4) // 5) * 5

def x(i):
    if len(rows) == 1:
        return left + plot_w / 2
    return left + i * plot_w / (len(rows) - 1)

def y(v):
    return top + plot_h - v / ymax * plot_h

parts = [
    f'<svg xmlns="http://www.w3.org/2000/svg" '
    f'width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
    '<rect width="100%" height="100%" fill="white"/>',
    '<text x="450" y="32" text-anchor="middle" '
    'font-size="21" font-weight="bold">'
    'Project 26134 - Coverage Growth Baseline</text>'
]

for tick in range(0, ymax + 1, max(1, ymax // 5)):
    yy = y(tick)
    parts.append(
        f'<line x1="{left}" y1="{yy}" x2="{W-right}" '
        f'y2="{yy}" stroke="#dddddd"/>'
    )
    parts.append(
        f'<text x="{left-15}" y="{yy+5}" '
        f'text-anchor="end" font-size="13">{tick}</text>'
    )

points = " ".join(
    f"{x(i)},{y(v)}" for i, v in enumerate(values)
)

parts.append(
    f'<polyline points="{points}" fill="none" '
    'stroke="#1565c0" stroke-width="3"/>'
)

for i, value in enumerate(values):
    xx, yy = x(i), y(value)
    parts.append(
        f'<circle cx="{xx}" cy="{yy}" r="6" fill="#1565c0"/>'
    )
    parts.append(
        f'<text x="{xx}" y="{yy-14}" text-anchor="middle" '
        f'font-size="14">{value}</text>'
    )
    parts.append(
        f'<text x="{xx}" y="{H-bottom+28}" text-anchor="middle" '
        f'font-size="13">{escape(names[i])}</text>'
    )

parts.extend([
    f'<text x="{W/2}" y="{H-20}" text-anchor="middle" '
    'font-size="15">Testcase</text>',
    f'<text x="20" y="{H/2}" text-anchor="middle" '
    'font-size="15" transform="rotate(-90 20 {H/2})">'
    'Cumulative unique coverage points</text>',
    '</svg>'
])

out = Path(sys.argv[2])
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("\n".join(parts) + "\n")

print("GRAPH:", out)
print("TESTCASES:", len(rows))
print("FINAL UNIQUE COVERAGE:", values[-1])
