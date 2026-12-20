# System Call Fuzzer and Kernel Sanitizers

## 1. Tổng quan dự án

Đồ án Hệ điều hành 26134 – Đại học Bách khoa Hà Nội.

Dự án xây dựng hệ thống kiểm thử tự động các system call
trên hệ điều hành xv6-RISC-V bằng QEMU.

### Thành viên

| Họ và tên | MSSV | Phụ trách |
|---|---|---|
| Đoàn Mạnh Cường | 20233291 | System Call Fuzzer |
| Đinh Anh Minh | 20233522 | Kernel Coverage |
| Trần Tiến Đạt | 20233313 | Memory Sanitizer |

### Chức năng chính

- Sinh chuỗi system call bằng grammar và seed.
- Thực thi testcase trên xv6 thông qua QEMU.
- Thu thập và thống kê kernel coverage.
- Kiểm tra lỗi bộ nhớ và rò rỉ tài nguyên.
- Tối giản testcase và hỗ trợ replay.
- Xuất dữ liệu và biểu đồ coverage.

## 2. Cấu trúc dự án

```text
HeDieuHanh/
├── kernel/          # Mã nguồn kernel xv6
├── kernel_patches/  # Coverage và memory sanitizer
├── user/            # Chương trình chạy trong xv6
├── fuzzer/          # Grammar, runner và minimizer
├── scripts/         # Demo, replay và vẽ biểu đồ
├── tests/           # Kiểm thử Python và C
├── artifacts/       # Kết quả thực nghiệm
├── mkfs/            # Công cụ tạo filesystem
├── Makefile         # Build và chạy dự án
└── README.md
```

## 3. Hướng dẫn chạy

### 3.1. Cài đặt môi trường trên Ubuntu

```bash
sudo apt update
sudo apt install -y git build-essential gcc-riscv64-linux-gnu binutils-riscv64-linux-gnu qemu-system-misc bc perl python3 python3-venv
```

Clone dự án:

```bash
git clone https://github.com/DoanCuong2401/HeDieuHanh.git
cd HeDieuHanh
```

Cài đặt thư viện Python:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r scripts/requirements-dev.txt
```

### 3.2. Build chương trình

```bash
make -j"$(nproc)" kernel/kernel fs.img fuzz-build PLANTED_BUG_MASK=0
```

### 3.3. Khởi động xv6

```bash
make CPUS=3 qemu
```

Trong shell xv6, chạy lần lượt:

```bash
ls
echo hello
forktest
```

Kết quả mong muốn:

```text
hello
fork test OK
```

Thoát QEMU bằng Ctrl+A, sau đó nhấn X.

Các lệnh tiếp theo chạy trong terminal Ubuntu.

### 3.4. Kiểm thử Grammar

```bash
python -m fuzzer.grammar --seed 26134 --length 10
```

### 3.5. Kiểm thử các module

```bash
python -m pytest tests/ -q
```

### 3.6. Kiểm thử Kernel Sanitizer

```bash
python scripts/check_kernel_hooks.py
```

### 3.7. Chạy Fuzzer trên QEMU

```bash
OUT=$(mktemp -d /tmp/xv6-demo.XXXXXX)
```

```bash
python -m fuzzer.kernel_campaign run \
  --kbug-mask 0 --iters 3 --length 8 \
  --seed 26134 --jobs 1 --timeout 10 \
  --expect 0 --out "$OUT/control"
```

### 3.8. Xem kết quả thực nghiệm đã lưu

```bash
python -m json.tool artifacts/evaluation/seed26134/evaluation.json
```

Kết quả thực nghiệm tại
`artifacts/evaluation/seed26134/` bao gồm các lỗi
KB1–KB5 được cài đặt có chủ đích, testcase tối giản
và dữ liệu replay đã lưu.

### 3.9. Vẽ và hiển thị biểu đồ Coverage

```bash
python scripts/plot_coverage.py \
  --input "$OUT/control/coverage.csv" \
  --output "$OUT/coverage.png"
```

```bash
xdg-open "$OUT/coverage.png"
```

Coverage biểu diễn số kernel hook transitions tích lũy,
không phải tỷ lệ phần trăm mã nguồn kernel.

### 3.10. Chạy demo tích hợp

```bash
python scripts/demo_reliability.py \
  --run --output-dir "$OUT/demo"
```

Kết quả mong muốn:

```text
fork test OK
ALL TESTS PASSED
[summary] status=PASS
```

Demo tích hợp thực hiện kiểm thử trên QEMU
và các fixture mô phỏng riêng trên host.