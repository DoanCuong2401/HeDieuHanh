"""Synthetic CSV validation examples, not empirical coverage measurements."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import matplotlib
import matplotlib.pyplot as plt
from PIL import Image

from scripts.plot_coverage import load_coverage, plot_coverage


class CoveragePlotTests(unittest.TestCase):
    def test_provenance_labels_and_exact_recorded_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.csv"
            for origin, kind, phrase in (
                ("simulation", "synthetic_labels", "Simulated"),
                ("qemu", "selected_hook_transitions", "Selected-Hook"),
            ):
                path.write_text("workload_index,total_cov_edges,origin,coverage_kind\n"
                                f"1,3,{origin},{kind}\n4,7,{origin},{kind}\n")
                data = load_coverage(path)
                self.assertEqual(data.indices, (1, 4))
                self.assertEqual(data.counts, (3, 7))
                self.assertIn(phrase, data.title)
                self.assertEqual(data.coverage_kind, kind)
            path.write_text("iter,total_cov_edges\n0,0\n100,87\n1000,87\n")
            legacy = load_coverage(path)
            self.assertEqual(legacy.origin, "unverified")
            self.assertIn("Unverified", legacy.title)
            self.assertEqual(legacy.counts, (0, 87, 87))

    def test_rejects_bad_columns_numbers_order_and_provenance(self):
        bad_inputs = (
            "", "iter,wrong\n0,1\n", "iter,iter,total_cov_edges\n0,0,1\n",
            "iter,,total_cov_edges\n0,x,1\n", "iter,total_cov_edges\n",
            "iter,total_cov_edges\n0,1,extra\n", "iter,total_cov_edges\n0\n",
            "iter,total_cov_edges\n0,\n", "iter,total_cov_edges\n-1,1\n",
            "iter,total_cov_edges\n0,-1\n", "iter,total_cov_edges\n0,1.5\n",
            "iter,total_cov_edges\n0,NaN\n", "iter,total_cov_edges\n0,inf\n",
            "iter,total_cov_edges\ntrue,1\n", "iter,total_cov_edges\n0,18446744073709551616\n",
            "iter,total_cov_edges\n0,3\n1,2\n", "iter,total_cov_edges\n1,1\n1,2\n",
            "iter,total_cov_edges\n2,1\n1,2\n",
            "iter,total_cov_edges,elapsed_sec\n0,1,nan\n",
            "iter,total_cov_edges,elapsed_sec\n0,1,-1\n",
            "iter,total_cov_edges,elapsed_sec\n0,1,2\n1,2,1\n",
            "iter,total_cov_edges,unique_cases_found\n0,1,2\n1,2,1\n",
            "iter,total_cov_edges,origin\n0,1,qemu\n",
            "iter,total_cov_edges,origin,coverage_kind\n0,1,qemu,synthetic_labels\n",
            "iter,total_cov_edges,origin,coverage_kind\n0,1,synthetic_fixture,synthetic_labels\n",
            "iter,total_cov_edges,origin,coverage_kind\n0,1,simulation,synthetic_labels\n1,2,qemu,selected_hook_transitions\n",
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            output = Path(directory) / "keep.png"
            output.write_bytes(b"preserve existing output")
            for content in bad_inputs:
                path.write_text(content)
                with self.subTest(content=content), self.assertRaises(ValueError):
                    plot_coverage(path, output)
                self.assertEqual(output.read_bytes(), b"preserve existing output")

    def test_explicit_index_selection_for_ambiguous_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.csv"
            path.write_text("iter,workload_index,total_cov_edges\n5,1,2\n")
            with self.assertRaises(ValueError):
                load_coverage(path)
            self.assertEqual(load_coverage(path, index_column="workload_index").indices, (1,))
            with self.assertRaises(ValueError):
                load_coverage(path, index_column="elapsed_sec")

    def test_agg_png_metadata_empty_coverage_and_figure_cleanup(self):
        self.assertEqual(matplotlib.get_backend().lower(), "agg")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.csv"
            path.write_text("iter,total_cov_edges,origin,coverage_kind\n0,0,simulation,synthetic_labels\n")
            original = path.read_bytes()
            output = Path(directory) / "nested" / "figure.custom"
            figures = plt.get_fignums()
            data = plot_coverage(path, output)
            self.assertEqual(data.counts, (0,))  # Legitimate observed zero; no invented growth.
            self.assertTrue(output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            with Image.open(output) as image:
                self.assertEqual(image.format, "PNG")
                self.assertIn("Simulated", image.info["Title"])
                self.assertIn("synthetic_labels", image.info["Description"])
            self.assertEqual(figures, plt.get_fignums())
            self.assertEqual(path.read_bytes(), original)
            with self.assertRaises(ValueError):
                plot_coverage(path, path)

    def test_cli_headless_with_interactive_backend_requested(self):
        script = Path(__file__).resolve().parents[1] / "scripts/plot_coverage.py"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            csv = root / "input.csv"
            csv.write_text("iter,total_cov_edges\n0,0\n")
            env = {**os.environ, "DISPLAY": "", "MPLBACKEND": "TkAgg", "MPLCONFIGDIR": str(root / "mpl")}
            result = subprocess.run([sys.executable, str(script), "--input", str(csv),
                                     "--output", str(root / "headless.png")],
                                    env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((root / "headless.png").is_file())


if __name__ == "__main__":
    unittest.main()
