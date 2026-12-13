import json
import sys
from pathlib import Path

# Nhận tên file log từ dòng lệnh
if len(sys.argv) not in (2, 3):
    raise SystemExit(
        "Usage: san_log_parser.py input.log [testcase_id]"
    )

log_file = sys.argv[1]

if not Path(log_file).is_file():
    raise SystemExit(
        f"ERROR: Log file not found: {log_file}"
    )

testcase_id = sys.argv[2] if len(sys.argv) > 2 else "UNKNOWN"

events = []
current_case = None
current_phase = None
sequence_valid = True

begin_count = 0
end_count = 0
fuzzing_completed = False
# Đọc từng dòng trong file log
with open(log_file, "r") as f:
    for line in f:
        line = line.strip()

        # Kiem tra Fuzzer hoan thanh
        if line in (
            "=== FUZZING COMPLETED ===",
            "=== WEEK 7 FUZZING COMPLETED ===",
        ):
            fuzzing_completed = True
            continue

        # Nhan dien testcase bat dau hoac ket thuc
        if line.startswith("[FUZZ-CASE]"):
            fields = {}

            for item in line.split()[1:]:
                if "=" in item:
                    key, value = item.split("=", 1)
                    fields[key] = value

            if fields.get("status") == "BEGIN":
                begin_count += 1
                if current_case is not None or not fields.get("id"):
                    sequence_valid = False
                current_case = fields.get("id")
                current_phase = fields.get("phase", "FUZZ")

            elif fields.get("status") == "END":
                end_count += 1
                if (current_case is None
                        or current_case != fields.get("id")
                        or current_phase != fields.get("phase", "FUZZ")):
                    sequence_valid = False
                current_case = None
                current_phase = None

            continue

        # Chỉ xử lý dòng chứa sự kiện Sanitizer
        if not line.startswith("[SAN-EVENT]"):
            continue

        event = {}

        # Tách các trường key=value
        fields = line.split()[1:]

        for field in fields:
            if "=" not in field:
                continue

            key, value = field.split("=", 1)

            if key:
                event[key] = value

        # Gan su kien loi voi testcase dang chay
        if current_case is not None:
            event["fuzzer_case_id"] = current_case
            event["phase"] = current_phase

        events.append(event)


# Kiem tra lan chay Fuzzer da hoan thanh hay chua
run_completed = (
    begin_count > 0
    and begin_count == end_count
    and current_case is None
    and fuzzing_completed
    and sequence_valid
)

# Phan loai ket qua
if len(events) > 0:
    status = "SANITIZER_EVENT"
elif run_completed:
    status = "NO_EVENT"
else:
    status = "INCOMPLETE"

# Chuyển danh sách sự kiện thành JSON
result = {
    "testcase_id": testcase_id,
    "begin_count": begin_count,
    "end_count": end_count,
    "fuzzing_completed": fuzzing_completed,
    "run_completed": run_completed,
    "status": status,
    "event_count": len(events),
    "events": events
}

print(json.dumps(result, indent=4))