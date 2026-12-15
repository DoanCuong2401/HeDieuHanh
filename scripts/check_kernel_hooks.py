"""Compile/run isolated host C checks with UBSan; never boot injected faults.

Run from any directory with python3 scripts/check_kernel_hooks.py.
Requires GCC (or --cc with compatible flags) and POSIX threads. TMPDIR can
select a writable scratch directory. Binaries are removed on completion.
"""

import argparse
from pathlib import Path
import subprocess
import tempfile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="gcc", help="host C compiler executable")
    options = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    common = [options.cc, "-std=gnu99", "-Wall", "-Wextra", "-Werror",
              "-fno-builtin", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-I."]
    cases = [
        ("kcov_san", ["tests/test_kcov_san.c"], []),
        ("fuzz_cov", ["tests/test_fuzz_cov.c"], []),
        ("concurrency", ["tests/test_kcov_concurrency.c"], ["-pthread"]),
        ("ksan_shadow", ["tests/test_ksan_shadow.c", "kernel_patches/ksan_shadow.c"],
         ["-DKSAN_BASE=arena", "-include", "tests/ksan_arena.h"]),
        ("fixtures_disabled", ["tests/test_planted_bugs.c", "kernel_patches/planted_bugs.c"],
         ["-DPLANTED_BUG_MASK=0"]),
        ("fixtures_mock_enabled", ["tests/test_planted_bugs.c", "kernel_patches/planted_bugs.c"],
         ["-DPLANTED_BUG_MASK=31"]),
    ]
    with tempfile.TemporaryDirectory(prefix="xv6-hook-tests-") as directory:
        for name, sources, flags in cases:
            binary = Path(directory) / name
            subprocess.run([*common, *flags, *sources, "kernel_patches/kcov_san.c",
                            "-o", str(binary)], cwd=root, check=True)
            subprocess.run([str(binary)], cwd=root, check=True)
            print(f"PASS {name}", flush=True)


if __name__ == "__main__":
    main()
