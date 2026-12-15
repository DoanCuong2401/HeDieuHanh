"""Plot cumulative coverage from a fuzzer CSV log as a PNG image."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt


def plot_coverage(input_path: Path, output_path: Path) -> None:
    iterations: list[int] = []
    coverage: list[int] = []
    with input_path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if not {"iter", "total_cov_edges"}.issubset(reader.fieldnames or []):
            raise ValueError("CSV must contain 'iter' and 'total_cov_edges' columns")
        for row in reader:
            iterations.append(int(row["iter"]))
            coverage.append(int(row["total_cov_edges"]))

    fig, ax = plt.subplots(figsize=(8, 4.5))
    try:
        ax.plot(iterations, coverage, linewidth=1.8)
        ax.set_title("Coverage Growth")
        ax.set_xlabel("Iteration")
        ax.set_ylabel("Total Coverage Edges")
        ax.grid(True, alpha=0.25)
        fig.tight_layout()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        # Explicit format keeps the output PNG even with a custom filename.
        fig.savefig(output_path, format="png", dpi=150)
    finally:
        plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=Path("artifacts/cov_log.csv"))
    parser.add_argument("--output", type=Path,
                        default=Path("artifacts/coverage_growth.png"))
    options = parser.parse_args()
    try:
        plot_coverage(options.input, options.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
