import json
import sys
from pathlib import Path

# Nhận thư mục chứa kết quả JSON
if len(sys.argv) != 2:
    raise SystemExit(
        "Usage: san_summary.py results_directory"
    )

results_dir = Path(sys.argv[1])

if not results_dir.is_dir():
    raise SystemExit(
        f"ERROR: Directory not found: {results_dir}"
    )

result_files = sorted(results_dir.glob("*.json"))

if not result_files:
    raise SystemExit(
        "ERROR: No JSON result files found"
    )

total_tests = 0
tests_with_events = 0
total_events = 0
tests_no_event = 0
tests_incomplete = 0

# Đọc lần lượt các file JSON
for file_path in result_files:

    try:
        with open(file_path, "r") as f:
            result = json.load(f)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"ERROR: Invalid JSON {file_path}: {exc}")

    if not isinstance(result, dict):
        raise SystemExit(f"ERROR: Invalid result object: {file_path}")

    testcase_id = result.get("testcase_id")
    event_count = result.get("event_count")
    events = result.get("events")

    if (
        not isinstance(testcase_id, str)
        or not testcase_id
        or type(event_count) is not int
        or event_count < 0
        or not isinstance(events, list)
        or event_count != len(events)
    ):
        raise SystemExit(f"ERROR: Invalid result data: {file_path}")

    total_tests += 1
    total_events += event_count

    if event_count > 0:
        tests_with_events += 1
        status = "SANITIZER_EVENT"
    elif result.get("status") == "NO_EVENT" and result.get("run_completed"):
        status = "NO_EVENT"
        tests_no_event += 1
    else:
        status = "INCOMPLETE"
        tests_incomplete += 1

    print(f"{testcase_id}: {status} ({event_count} events)")

# In báo cáo tổng hợp
print("\n=== SANITIZER SUMMARY ===")
print(f"Total testcases: {total_tests}")
print(f"Testcases with events: {tests_with_events}")
print(f"Total sanitizer events: {total_events}")
print(f"Completed without events: {tests_no_event}")
print(f"Incomplete runs: {tests_incomplete}")
