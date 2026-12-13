import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

checks = [
    (
        "Memory Tools",
        ["tools/test_mem_tools.py"],
    ),
    (
        "Sanitizer Reporting",
        ["tools/test_san_tools.py"],
    ),
    (
        "Coverage Baseline",
        [
            "tools/check_coverage_csv.py",
            "results/coverage/baseline.csv",
        ],
    ),
    (
        "Coverage CPU1",
        [
            "tools/check_coverage_csv.py",
            "results/coverage/mem-accounting-cpu1.csv",
        ],
    ),
    (
        "Coverage CPU4",
        [
            "tools/check_coverage_csv.py",
            "results/coverage/mem-accounting-cpu4.csv",
        ],
    ),
]

passed = 0

for name, args in checks:
    print("\n=====", name, "=====", flush=True)

    result = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
    )

    if result.returncode == 0:
        print(name, ": PASS")
        passed += 1
    else:
        print(name, ": FAIL")

for cpu in (1, 4):
    name = f"Memory Recovery CPU{cpu}"
    path = ROOT / (
        f"results/functional/memory-recovery-cpu{cpu}.log"
    )

    checks.append((name, []))

    if path.exists():
        lines = path.read_text().splitlines()
        ok = (
            "[MEM-RECOVERY] RESULT: PASS" in lines
            and "[MEM-ACCOUNTING] RESULT: PASS" in lines
        )
    else:
        ok = False

    print(name, ": PASS" if ok else ": FAIL")

    if ok:
        passed += 1

print("\n===== VERIFICATION SUMMARY =====")
print("PASSED:", passed)
print("TOTAL:", len(checks))
print("FAILED:", len(checks) - passed)

sys.exit(0 if passed == len(checks) else 1)
