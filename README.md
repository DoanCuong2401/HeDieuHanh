### 26134_System Call Fuzzer and Kernel Sanitizers_Đoàn Mạnh Cường_Trần Tiến Đạt_Đinh Anh Minh
# SYSTEM CALL FUZZER AND KERNEL SANITIZERS

## 1. Giới thiệu

Dự án phát triển hệ thống kiểm thử System Call trên hệ điều hành
xv6-RISC-V, tích hợp ba module chính:

- System Call Fuzzer – Đoàn Mạnh Cường.
- Kernel Coverage – Đinh Anh Minh.
- Memory Sanitizer – Trần Tiến Đạt.

Toàn bộ mã nguồn đã được tích hợp vào nhánh `main`.

## 2. Cài đặt môi trường

- Ubuntu Linux.
- RISC-V GCC Toolchain.
- QEMU RISC-V.
- Python 3.

Cài đặt các công cụ cần thiết:

```bash
sudo apt update
sudo apt install -y build-essential gcc-riscv64-linux-gnu \
    binutils-riscv64-linux-gnu qemu-system-misc python3 bc
```

## 3. Tải mã nguồn

```bash
git clone --branch main --single-branch \
    https://github.com/DoanCuong2401/HeDieuHanh.git

cd HeDieuHanh
```

## 4. Chạy chương trình ở chế độ NORMAL

Biên dịch và khởi động xv6:

```bash
make clean
CPUS=4 make SAN_W6_TEST=0 SAN_W7_TEST=0 \
    qemu QEMU_EXTRA=-snapshot
```

Sau khi xv6 khởi động, thực hiện các lệnh tại dấu `$`.

### 4.1. Kernel Coverage

```bash
covdemo
```

Kết quả mong đợi:

```text
suite: snapshots=3/3 recorded=16 unique=5 overflow=0 [PASS]
```

### 4.2. System Call Fuzzer

```bash
fuzzer_week7 12345 10
```

Trong đó:

- `12345`: Seed khởi tạo.
- `10`: Số lượng testcase.

Có thể thực hiện tối đa 100 testcase mỗi lần chạy:

```bash
fuzzer_week7 12345 100
fuzzer_week7 54321 100
fuzzer_week7 98765 100
```

Kết quả thực nghiệm với seed 12345 và 100 testcase:

```text
=== WEEK 7 VALIDATION SUMMARY ===
Testcases executed: 100
Validation PASS: 100
Validation FAIL: 0
Coverage errors: 0
Total unique kernel coverage points: 13
Corpus entries: 4
Corpus replay: PASS
=== WEEK 7 FUZZING COMPLETED ===
```

Chương trình tự động thực hiện:

- Sinh testcase system call.
- Thu thập Kernel Coverage thực tế.
- Validation.
- Coverage-guided Corpus Management.
- Corpus Replay.
- Kiểm tra corruption trên các trang nhớ đã giải phóng.

Thoát QEMU bằng `Ctrl+A`, sau đó nhấn `X`.

## 5. Kiểm thử Memory Sanitizer

Trong Terminal Ubuntu:

```bash
make clean
CPUS=1 make SAN_W6_TEST=0 SAN_W7_TEST=1 \
    qemu QEMU_EXTRA=-snapshot
```

Kernel tự động thực hiện bốn bài kiểm thử:

| Test | Nội dung |
|---|---|
| SAN-T07 | Phát hiện ghi vào trang nhớ đã giải phóng |
| SAN-T08 | Xác định vị trí corruption đầu tiên |
| SAN-T09 | Kiểm tra false positive |
| SAN-T10 | Theo dõi trang nhớ chưa được giải phóng |

Kết quả đã kiểm chứng: 4/4 PASS.

## 6. Chạy tích hợp cả ba module

Thoát QEMU trước khi chuyển cấu hình.

Trong Terminal Ubuntu:

```bash
make clean
CPUS=1 make SAN_W6_TEST=1 SAN_W7_TEST=0 \
    qemu QEMU_EXTRA=-snapshot \
    2>&1 | tee /tmp/demo-san.log
```

Trong xv6:

```bash
fuzzer_week7 12345 10 san
```

Chương trình thực hiện lần lượt:

1. System Call Fuzzing.
2. Kernel Coverage.
3. Testcase Validation.
4. Corpus Replay.
5. Kích hoạt bài kiểm thử Memory Sanitizer.

Kết quả mong đợi:

```text
Validation PASS: 10
Validation FAIL: 0
Coverage errors: 0
Total unique kernel coverage points: 13
Corpus entries: 4
Corpus replay: PASS

[FUZZ-CASE] id=11 phase=SAN status=BEGIN
[SAN-T03] Starting integration test
[SAN-EVENT] type=FREED_PAGE_CORRUPTION ...
panic: memory sanitizer
```

Kernel panic trong trường hợp này là kết quả mong đợi
do bài kiểm thử chủ động tạo lỗi bộ nhớ.

## 7. Phân tích log

Thoát QEMU và chạy trong Terminal Ubuntu:

```bash
python3 tools/san_log_parser.py \
    /tmp/demo-san.log SAN-DEMO
```

Kết quả phân tích chính:

| Thông số | Kết quả |
|---|---|
| Status | SANITIZER_EVENT |
| Event count | 1 |
| Fuzzer case ID | 11 |
| Phase | SAN |
| Error type | FREED_PAGE_CORRUPTION |
| Offset | 100 |
| Expected | 0x1 |
| Actual | 0x63 |

### Tổng hợp NORMAL và SAN

Tạo log NORMAL độc lập:

```bash
make clean
CPUS=1 make SAN_W6_TEST=0 SAN_W7_TEST=0 \
    qemu QEMU_EXTRA=-snapshot \
    2>&1 | tee /tmp/demo-normal.log
```

Trong xv6 chỉ chạy một phiên Fuzzer:

```bash
fuzzer_week7 12345 10
```

Thoát QEMU và thực hiện:

```bash
mkdir -p /tmp/demo-results

python3 tools/san_log_parser.py \
    /tmp/demo-normal.log NORMAL-DEMO \
    > /tmp/demo-results/normal.json

python3 tools/san_log_parser.py \
    /tmp/demo-san.log SAN-DEMO \
    > /tmp/demo-results/sanitizer.json

python3 tools/san_summary.py /tmp/demo-results
```

## 8. Kiểm thử tự động

Khôi phục cấu hình mặc định:

```bash
make clean
make -j2 SAN_W6_TEST=0 SAN_W7_TEST=0 kernel/kernel fs.img
```

Chạy lần lượt:

```bash
# Kernel Coverage Regression
CPUS=1 ./test-xv6.py coverage
CPUS=4 ./test-xv6.py coverage

# Full User Tests
CPUS=4 ./test-xv6.py usertests

# Filesystem Crash Tests
CPUS=4 ./test-xv6.py crash
```

## 9. Kết quả kiểm thử

| Test | Result |
|---|---|
| System Call Fuzzer Regression | 210/210 PASS |
| Kernel Coverage CPU 1 | PASS |
| Kernel Coverage CPU 4 | PASS |
| Corpus Replay | PASS |
| Memory Sanitizer SAN-T03 | PASS |
| Memory Sanitizer SAN-T07–T10 | 4/4 PASS |
| Log Parser | 7/7 PASS |
| Summary Tool | PASS |
| Full User Tests | PASS |
| Local Filesystem Crash Tests | PASS |
| GitHub Actions Linux | PASS |
| GitHub Actions macOS | PASS |
| Final Main Branch Verification | 100/100 PASS |

## 10. Các cấu hình chạy chương trình

| SAN_W6_TEST | SAN_W7_TEST | Chức năng |
|---|---|---|
| 0 | 0 | Chạy bình thường |
| 0 | 1 | Kiểm thử riêng Memory Sanitizer |
| 1 | 0 | Kiểm thử tích hợp Fuzzer và Sanitizer |

**Lưu ý:**

- Luôn chạy `make clean` trước khi chuyển cấu hình.
- Thoát QEMU bằng `Ctrl+A`, sau đó nhấn `X`.
- Không chạy đồng thời nhiều phiên kiểm thử.
- Mỗi file log dành cho Log Parser chỉ nên chứa một phiên Fuzzer.
- Memory Sanitizer hiện tập trung phát hiện freed-page corruption.
- Kernel Coverage dựa trên các điểm instrumentation trong kernel.
- SAN-T03 là bài kiểm thử lỗi cài sẵn.
- Filesystem Crash Tests có thể phụ thuộc thời điểm mô phỏng sự cố.

## 11. Thông tin phiên bản tích hợp

- Branch: `main`
- Stable merge commit: `7e4a164`
- Pull Request: #19
- Stable tag: `v0.9-stable-integration`
- GitHub Actions main: Workflow #45 – PASS
- GitHub Actions stable tag: Workflow #46 – PASS
- Main executable: `fuzzer_week7`

## 12. Memory Accounting

The allocator maintains six statistics:

- total_pages
- free_pages
- allocated_pages
- alloc_count
- free_count
- peak_allocated

### Run integration test

    make clean
    make SAN_MEM_TEST=1 CPUS=1 qemu QEMU_EXTRA=-snapshot

Expected result:

    [MEM-ACCOUNTING] RESULT: PASS

Memory accounting provides aggregate statistics,
not complete memory leak attribution.

See docs/memory-accounting.md for details.
