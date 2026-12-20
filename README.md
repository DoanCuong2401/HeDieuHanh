# 26134 — System Call Fuzzer and Kernel Sanitizers

## 1. Tổng quan dự án

Đồ án Hệ điều hành trên xv6-RISC-V tại Đại học Bách khoa Hà Nội. Hệ thống sinh chuỗi system call bằng grammar có seed, thực thi trong QEMU, thu thập kernel coverage, kiểm tra bộ nhớ, tối giản testcase và hỗ trợ replay.

| Thành viên | MSSV | Phụ trách |
|---|---|---|
| Đoàn Mạnh Cường | 20233291 | System Call Fuzzer |
| Đinh Anh Minh | 20233522 | Kernel Coverage |
| Trần Tiến Đạt | 20233313 | Memory Sanitizer |

**Luồng hoạt động:** Grammar → QEMU runner → xv6 guest → Coverage / Sanitizer → Log, CSV, báo cáo và biểu đồ.

## 2. Cấu trúc dự án

```text
HeDieuHanh/
├── kernel/          # Mã nguồn kernel xv6
├── kernel_patches/  # Coverage, sanitizer và các lỗi thử nghiệm
├── user/            # Chương trình thực thi bên trong xv6
├── fuzzer/          # Grammar, runner, minimizer, campaign
├── scripts/         # Kiểm thử, demo, replay, vẽ biểu đồ
├── tests/           # Unit test Python và C harness
├── artifacts/       # Bằng chứng và kết quả thực nghiệm
├── mkfs/            # Tạo filesystem cho xv6
├── Makefile         # Các mục tiêu build và chạy
└── README.md
```

## 3. Hướng dẫn cài đặt và chạy

### 3.1. Chuẩn bị hệ điều hành

Khuyến nghị **Ubuntu 24.04 LTS**. Ubuntu 22.04 có thể sử dụng nếu QEMU đạt phiên bản tối thiểu mà Makefile yêu cầu. Các lệnh bên dưới dùng Bash trên Linux, không dùng PowerShell hoặc CMD.

- **Ubuntu/Linux:** mở terminal.
- **Windows 10/11:** cài Ubuntu trên WSL 2. Mở PowerShell với quyền Administrator, chạy `wsl --list --online`, sau đó `wsl --install -d Ubuntu-24.04` nếu bản phân phối này có trong danh sách. Khởi động lại nếu được yêu cầu, mở ứng dụng Ubuntu và tạo tài khoản Linux. Xem [hướng dẫn WSL của Microsoft](https://learn.microsoft.com/windows/wsl/install).
- **macOS:** khuyến nghị dùng máy ảo Ubuntu 24.04 phù hợp kiến trúc máy. Chạy các lệnh trong Ubuntu của máy ảo, không chạy lệnh apt trong macOS.

Các môi trường WSL 2 và macOS qua VM là phương án đề xuất, chưa được xác nhận chạy toàn bộ dự án trên mọi cấu hình máy. Không yêu cầu cài VS Code nếu đã có terminal Ubuntu.

### 3.2. Cài công cụ và clone mã nguồn

Trong terminal Ubuntu:

```bash
sudo apt update
sudo apt install -y git build-essential gcc-riscv64-linux-gnu binutils-riscv64-linux-gnu qemu-system-misc bc perl python3 python3-venv
```

```bash
cd "$HOME"
git clone https://github.com/DoanCuong2401/HeDieuHanh.git
cd HeDieuHanh
```

Nếu đã clone, chỉ chuyển đến thư mục dự án hiện tại. Chọn đường dẫn không chứa dấu cách; trên WSL nên lưu repo trong thư mục home Linux, không phải ổ đĩa Windows.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r scripts/requirements-dev.txt
python -m pip check
```

Kiểm tra môi trường:

```bash
riscv64-linux-gnu-gcc --version
qemu-system-riscv64 --version
python --version
make check-qemu-version
```

**Mong đợi:** mọi công cụ đều tồn tại, không có lỗi dependency hoặc lỗi phiên bản QEMU. Nếu QEMU quá cũ, dùng Ubuntu 24.04 hoặc cài bản QEMU tương thích trước khi tiếp tục.

### 3.3. Khởi tạo nơi lưu kết quả

```bash
set -o pipefail
export OUT=$(mktemp -d "$HOME/xv6-demo.XXXXXX")
export BASE="$PWD/artifacts/evaluation/seed26134"
export CONTROL="$OUT/control"
echo "$OUT"
```

**Mong đợi:** đường dẫn thư mục kết quả mới. Giữ nguyên terminal trong suốt buổi demo. Nếu mở terminal mới, vào lại repo, chạy `source .venv/bin/activate` và đặt lại OUT thành đường dẫn đã in trước đó, rồi đặt lại BASE và CONTROL.

Không cần tạo alias hoặc file cấu hình riêng như `~/.xv6-demo`. Không chạy Python trong shell xv6.

### 3.4. Build và khởi động xv6 (R04)

Build kernel thường, filesystem và fuzzkernel với lỗi cài đặt có chủ đích tắt:

```bash
make -B kernel_patches/planted_bugs.o PLANTED_BUG_MASK=0
make -j"$(nproc)" kernel/kernel fs.img fuzz-build PLANTED_BUG_MASK=0
```

**Mong đợi:** build thành công, có `kernel/kernel`, `kernel/fuzzkernel` và `fs.img`.

Khởi động:

```bash
make CPUS=3 qemu PLANTED_BUG_MASK=0
```

Chờ `xv6 kernel is booting`, `init: starting sh` và dấu nhắc `$` của xv6.

Gõ từng lệnh bên trong **xv6**:

```text
ls
echo hello
forktest
```

**Mong đợi:** danh sách file, `hello` và `fork test OK`.

Có thể chọn chạy kiểm thử hồi quy đầy đủ nếu đủ thời gian:

```text
usertests -q
```

**Mong đợi:** `ALL TESTS PASSED`. Có thể bỏ qua tại đây nếu sẽ chạy demo tích hợp ở mục 3.12.

Nhấn **Ctrl+A**, thả rồi nhấn **X** để thoát QEMU. Từ mục tiếp theo, chạy trong Ubuntu (dấu nhắc có tên người dùng và `(.venv)`).

### 3.5. R01 — Grammar và seed

Sinh chuỗi 10 syscall và lưu kết quả:

```bash
python -m fuzzer.grammar --seed 26134 --length 10 | tee "$OUT/g1.json"
```

Chạy lại với cùng seed và so sánh:

```bash
python -m fuzzer.grammar --seed 26134 --length 10 > "$OUT/g2.json"
diff -s "$OUT/g1.json" "$OUT/g2.json"
```

**Mong đợi:** thông báo `are identical`.

Thử seed khác:

```bash
python -m fuzzer.grammar --seed 12345 --length 10 > "$OUT/g3.json"
diff -q "$OUT/g1.json" "$OUT/g3.json"
```

**Mong đợi:** thông báo `differ` (diff exit 1 là kết quả mong muốn trong ví dụ này).

```bash
python -m pytest tests/test_grammar.py -v
```

**Mong đợi:** tất cả test PASS; log tham chiếu: 12 passed, 96 subtests passed.

### 3.6. R02 — Kernel coverage

```bash
python -m pytest tests/test_coverage_scope.py -v
```

Đo coverage trực tiếp trên QEMU bằng workload đọc file bình thường:

```bash
python - <<'PY'
from fuzzer.xv6_runner import Xv6Runner

ops = [{"name": "open", "args": ["README", 0]},
       {"name": "read", "args": [3, 16]},
       {"name": "close", "args": [3]}]
r = Xv6Runner(build=False, timeout=30)(ops)
assert r.status == "completed" and r.exit_code == 0 and r.guest_exit == 0
assert r.returns == ((0, 3), (1, 16), (2, 0))
assert r.coverage, "No coverage observed"
print("PASS: QEMU completed; returns:", r.returns)
print("Observed coverage:", r.coverage)
PY
```

**Mong đợi:** test PASS, workload completed, coverage khác rỗng. Coverage đo tại các hook được chọn, không phải tỷ lệ phần trăm kernel.

### 3.7. R03 — Page poisoning / sanitizer

```bash
python scripts/check_kernel_hooks.py | tee "$OUT/san.log"
```

```bash
grep '^PASS ' "$OUT/san.log"
```

**Mong đợi:** các marker PASS của kcov_san, fuzz_cov, concurrency, ksan_shadow và fixture; log tham chiếu có 6 marker. Đây là C harness trên host, không phải phát hiện lỗi kernel mới.

### 3.8. R05 — Kết quả năm lỗi kernel đã lưu

```bash
python -m json.tool "$BASE/evaluation.json"
```

**Mong đợi:** hai danh sách found_in_isolation và found_in_combined_kernel đều có KB1–KB5, control_defects=0, pass=true.

Đọc kết quả đối chứng và tổng hợp:

```bash
python -m json.tool "$BASE/control/summary.json"
python -m json.tool "$BASE/all/summary.json"
```

Đây là kết quả thực nghiệm lưu trong repo, không phải một lần chạy kernel lỗi mới.

### 3.9. R06 / R08 — Reproducer và minimizer

Kiểm thử thuật toán minimization:

```bash
python -m pytest tests/test_minimizer.py -v
```

**Mong đợi:** tất cả test PASS (log tham chiếu: 14 passed, 11 subtests passed).

Đọc và kiểm tra độ dài các record gốc/giảm đã lưu:

```bash
python - <<'PY'
import json
from pathlib import Path
base = Path("artifacts/evaluation/seed26134")
for i in range(1, 6):
    name = f"KB{i}"
    r = json.loads((base / name / "cases" / f"{name}.json").read_text())
    a, b = r["original_length"], r["minimized_length"]
    assert a == len(r["original_operations"])
    assert b == len(r["operations"]) and b < a
    assert r["replay"]["reproducible"]
    print(f"{name}: {a} -> {b} ({(1-b/a)*100:.2f}% reduction)")
PY
```

**Mong đợi:** KB1: 22 → 4; KB2: 19 → 3; KB3: 21 → 3; KB4: 19 → 3; KB5: 20 → 1 (dữ liệu đã lưu).

### 3.10. R07 — Leak detector

Kiểm tra accounting trên host:

```bash
grep 'alloc/free pairs' "$OUT/san.log"
```

Đọc chẩn đoán page leak từ record KB5 đã lưu:

```bash
python - <<'PY'
import json
from pathlib import Path
r = json.loads(Path("artifacts/evaluation/seed26134/KB5/cases/KB5.json").read_text())
assert r["status"] == "sanitizer_warning"
assert r["replay"]["reproducible"] and r["replay"]["absent_from_control"]
for name in ("original_operations", "operations"):
    e = r["replay"][name]
    warnings = [s for s in e["diagnostics"] if "WARNING page leak" in s]
    assert warnings
    print(name, warnings, "saved replay:", e["reproduced"], "/", r["replay"]["repeats"])
PY
```

**Mong đợi:** host accounting PASS; record gốc outstanding=3, record giảm outstanding=1, replay đã lưu 3/3. Không tuyên bố vừa gây ra lỗi leak mới.

### 3.11. R09 — Chạy fuzzer trực tiếp trên kernel đối chứng

```bash
python -m fuzzer.kernel_campaign run \
  --kbug-mask 0 --iters 3 --length 8 \
  --seed 26134 --jobs 1 --timeout 10 \
  --expect 0 --out "$CONTROL"
```

```bash
python -m json.tool "$CONTROL/summary.json"
head -n 5 "$CONTROL/coverage.csv"
```

**Mong đợi:** origin=qemu, completed=3, không có hang candidate hoặc planted-defect finding; coverage lớn hơn 0 (log tham chiếu: 30 transitions). Đây là smoke campaign đối chứng mới, không phải campaign kernel lỗi. Nếu máy chậm và bị timeout, xem log và cân nhắc tăng timeout.

### 3.12. Demo tích hợp R04 / R09 (có thể mất vài phút)

```bash
export DEMO="$OUT/demo-$(date +%s%N)"
python scripts/demo_reliability.py --run --output-dir "$DEMO"
```

```bash
REPORT=$(find "$DEMO/reports" -name summary.json -print -quit)
python -m json.tool "$REPORT"
```

**Mong đợi:** `fork test OK`, `ALL TESTS PASSED`, các dòng measured selected hooks, cuối cùng `[summary] status=PASS`. Các fixture EDU là mô phỏng host, phân biệt với coverage QEMU thật.

### 3.13. R10 — Vẽ và hiển thị biểu đồ coverage

Vẽ từ dữ liệu mới sinh tại mục 3.11:

```bash
python scripts/plot_coverage.py --input "$CONTROL/coverage.csv" --output "$OUT/coverage.png"
ls -lh "$OUT/coverage.png"
```

Mở biểu đồ nếu có giao diện đồ họa Linux:

```bash
xdg-open "$OUT/coverage.png"
```

Trong WSL, có thể mở thư mục chứa ảnh bằng `explorer.exe "$(wslpath -w "$OUT")"`, rồi mở `coverage.png`. Nếu dùng VS Code hoặc máy không có desktop, mở/tải PNG từ thư mục OUT.

Tùy chọn: vẽ lại biểu đồ thực nghiệm đối chứng 150 iterations từ CSV đã lưu:

```bash
python scripts/plot_coverage.py --input "$BASE/control/coverage.csv" --output "$OUT/full-coverage.png"
```

**Mong đợi:** PNG mở được; X là iterations, Y là số selected-hook transitions tích lũy, không phải %. Giá trị cuối đường biểu diễn phải tương ứng với dữ liệu CSV/summary của cùng campaign.

### 3.14. R11 — Replay

```bash
python -m unittest discover -s tests -p 'test_fixture_minimization.py' -v
```

Thực thi workload bình thường hai lần trên QEMU:

```bash
python - <<'PY'
from fuzzer.xv6_runner import Xv6Runner
ops = [{"name": "open", "args": ["README", 0]},
       {"name": "read", "args": [3, 16]},
       {"name": "close", "args": [3]}]
runner = Xv6Runner(build=False, timeout=30)
coverage = []
for i in range(1, 3):
    r = runner(ops)
    assert r.status == "completed" and r.exit_code == 0 and r.guest_exit == 0
    assert r.returns == ((0, 3), (1, 16), (2, 0))
    assert r.coverage
    coverage.append(r.coverage)
    print("Replay", i, ":", r.status, r.returns)
assert coverage[0] == coverage[1]
print("Replay 2/2: same coverage")
PY
```

**Mong đợi:** unit test OK, hai lần completed với cùng returns/coverage. Replay mới ở đây chỉ dành cho workload bình thường; record lỗi KB1–KB5 là bằng chứng lưu trước.

### 3.15. Tổng hợp kết quả và xử lý lỗi thường gặp

```bash
python -m pytest tests/ -q
echo "Kết quả nằm tại: $OUT"
```

- `python: command not found`: chạy `source .venv/bin/activate` trong repo.
- `forktest: command not found`: phải khởi động xv6 trước khi gõ forktest.
- `Permission denied` khi ghi file: kiểm tra `echo "$OUT"`, khởi tạo lại biến nếu rỗng; không chạy bằng sudo.
- Lỗi path chứa dấu cách: chuyển repo sang đường dẫn không có khoảng trắng.
- Thiếu artifact: kiểm tra `git ls-files artifacts` và đúng branch/commit; không tự tạo số liệu hay dùng log cũ như kết quả mới.
- `fs.img is up to date`: build đã cập nhật; không phải lỗi. Không commit binary phát sinh khi chỉ chỉnh README.

Số liệu tham chiếu lấy từ các kết quả đã cung cấp trước đó; số test, thời gian và coverage có thể thay đổi theo phiên bản mã nguồn và máy chạy. Chỉ đánh dấu PASS khi lệnh và điều kiện kiểm tra thực tế thành công. Hướng dẫn không bật kernel lỗi có chủ đích để chạy mới.
