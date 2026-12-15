# 26134 — System Call Fuzzer and Kernel Sanitizers

Bộ sinh và kiểm thử chuỗi syscall trên **xv6-RISC-V chạy bằng QEMU**, kết hợp selected-hook coverage, kiểm tra poison của allocator và memory accounting có giới hạn.

> **Phạm vi đã đối chiếu:** repository `https://github.com/DoanCuong2401/HeDieuHanh.git`, nhánh `main`, commit `186c456`, ngày 15/12/2026. README này phân biệt kết quả chạy lại khi rà soát với bằng chứng đã lưu trong repository. Không tuyên bố tìm được lỗ hổng xv6 chưa biết, độ phủ toàn kernel hay leak attribution đầy đủ. Fault injection không thuộc luồng chạy thường.

## Mục lục

1. [Tổng quan dự án](#tong-quan)
2. [Kiến trúc hệ thống](#kien-truc)
3. [Cấu trúc repository](#cau-truc)
4. [Môi trường Ubuntu](#moi-truong)
5. [Clone và xác định phiên bản](#clone)
6. [Bắt đầu nhanh — Quick Start](#quick-start)
7. [Các chế độ build và chạy](#cau-hinh)
8. [Sử dụng System Call Fuzzer](#fuzzer)
9. [Kernel Coverage](#coverage)
10. [Memory Sanitizer và Memory Accounting](#sanitizer)
11. [Vận hành tích hợp](#tich-hop)
12. [Phân tích log và kết quả](#phan-tich)
13. [Kiểm thử tự động và regression](#kiem-thu)
14. [Kết quả thực nghiệm](#ket-qua)
15. [Ma trận R01–R11](#ma-tran)
    - [Lệnh chạy và cách nhận biết đạt/không đạt từng yêu cầu](#chay-tung-yeu-cau)
16. [Demo 5–10 phút](#demo)
17. [Khắc phục sự cố](#su-co)
18. [Hạn chế và hướng phát triển](#han-che)
19. [Tham khảo và đóng góp](#tham-khao)

<a id="tong-quan"></a>
## 1. Tổng quan dự án

| Thuộc tính | Nội dung |
| --- | --- |
| Project ID | 26134 |
| Tên đề tài | System Call Fuzzer and Kernel Sanitizers |
| Nền tảng | xv6-RISC-V, QEMU, Ubuntu; host Python 3 và GCC |
| Repository chính thức | <https://github.com/DoanCuong2401/HeDieuHanh.git> |
| Nhánh mục tiêu | `main` |
| Mục tiêu | Sinh scenario syscall có seed; thực thi cô lập; ghi coverage và chẩn đoán; giảm chuỗi gây lỗi và replay có kiểm tra |

| Thành viên | Phân công |
| --- | --- |
| Đoàn Mạnh Cường | System Call Fuzzer |
| Đinh Anh Minh | Kernel Coverage |
| Trần Tiến Đạt | Memory Sanitizer |

**Trạng thái thực tế:** đã có grammar, backend simulation và QEMU, executor trong guest, compiler instrumentation trên hai file syscall, poison-on-free/check-on-reuse, shadow trạng thái trang/redzone cho pipe trong fuzz kernel, bộ giảm chuỗi và kiểm thử host. Chưa có coverage-guided mutation hoặc hàng đợi corpus chọn theo coverage.

Có ba loại bằng chứng khác nhau:

- **QEMU bình thường/đối chứng:** kernel không bật lỗi cố ý; kiểm thử vận hành và đo selected-hook coverage.
- **KB1–KB5:** lỗi được cài sẵn trong đường syscall thật của kernel riêng; bằng chứng QEMU đã lưu, không phải lỗ hổng mới. Không chạy lại các lỗi này trong đợt sửa tài liệu.
- **EDU001–EDU005:** fixture giáo dục tổng hợp trên host; không thực thi lỗi kernel.

Báo cáo hiện có: [báo cáo hoàn thiện](artifacts/reports/completion_26134.md). Các tiêu chí nghiệm thu R05–R06 vẫn chờ xác nhận theo chính báo cáo đó.

<a id="kien-truc"></a>
## 2. Kiến trúc hệ thống

```mermaid
flowchart TD
    G[SyscallGrammar: seed và mô hình FD] --> F[Fuzzer / chiến dịch đối chứng]
    F --> S[Backend simulation trên host]
    F --> X[Xv6Runner]
    X --> I[mkfs: scenario nhị phân và filesystem riêng]
    I --> Q[QEMU snapshot: fuzzkernel, một hart]
    Q --> E[fuzzexec: xác thực toàn input, fork worker, wait]
    E --> C[Syscall xv6]
    C --> T[trace-pc tại sysproc.c và sysfile.c]
    C --> A[kalloc / kfree: poison và shadow checks]
    T --> L[Bản ghi KCOV và FUZZ trên console]
    A --> L
    L --> R[Phân loại kết quả, tập transitions, CSV/JSON]
    R --> M[Minimizer: xóa thao tác, giữ định danh kết quả]
    M --> X
    R --> P[plot_coverage.py]
    N[Kernel thường + fs.img] --> O[QEMU: shell, forktest, usertests]
    H[Fixture EDU trên host] --> V[Giảm chuỗi và replay fixture]
```

[Fuzzer](fuzzer/fuzzer.py) gọi [adapter](fuzzer/xv6_runner.py); [QEMU runner](fuzzer/qemu_runner.py) quản lý tiến trình và console. [Executor](user/fuzzexec.c) chỉ chạy file scenario nhị phân, không sinh testcase trong xv6 shell. [Cấu hình build riêng](fuzzer/runner.mk) tránh đưa tracing hoặc mã lỗi KB vào kernel thường. Fixture EDU không đi vào dữ liệu coverage QEMU.

<a id="cau-truc"></a>
## 3. Cấu trúc repository

```text
HeDieuHanh/
├── README.md                    Tài liệu dự án này
├── README, LICENSE              Nguồn gốc xv6 và giấy phép MIT
├── Makefile                     Kernel thường, filesystem, QEMU
├── .github/workflows/test.yml    CI Linux, fuzzer và macOS
├── kernel/                      Kernel xv6 và binary fuzzkernel được Git theo dõi
├── user/                        Chương trình xv6, usertests, fuzzexec
├── mkfs/                        Công cụ host tạo filesystem image
├── kernel_patches/              Coverage, poison/accounting, shadow, mã lỗi cô lập
├── fuzzer/                      Grammar, runner, minimizer, fixture, chiến dịch
├── scripts/                     Kiểm thử C, demo, replay host, vẽ biểu đồ
├── tests/                       Python tests và C harness
└── artifacts/
    ├── evaluation/              seed26134, seed1-all, seed2-all
    ├── logs/completion/         usertests, crash, demo, stock_kill_init
    └── reports/                 completion_26134.md
```

Điểm bắt đầu đọc: [kernel/](kernel/), [user/](user/), [mkfs/](mkfs/), [kernel_patches/](kernel_patches/), [fuzzer/](fuzzer/), [scripts/](scripts/), [tests/](tests/), [artifacts/](artifacts/), [Makefile](Makefile), [workflow](.github/workflows/test.yml).

**Không có ở phiên bản đã kiểm tra:** các thư mục cấp gốc `tools/`, `docs/`, `report/`, `results/`, `logs/`; các chương trình `fuzzer_week7`, `covdemo`; các biến `SAN_W6_TEST`, `SAN_W7_TEST`, `SAN_MEM_TEST`, `QEMU_EXTRA`; các script `tools/san_log_parser.py`, `tools/san_summary.py`. Không dùng hướng dẫn của phiên bản khác để suy diễn các tên này. Log có thật nằm dưới [artifacts/logs/](artifacts/logs/), không phải thư mục cấp gốc.

<a id="moi-truong"></a>
## 4. Yêu cầu môi trường Ubuntu

Cần GCC host (UBSan, POSIX threads), GNU Make, RISC-V GCC/binutils, QEMU RISC-V **từ 7.2**, Python **từ 3.10**, `bc`, Perl. NumPy/Matplotlib phục vụ biểu đồ; pytest phục vụ kiểm thử. Không cần màn hình đồ họa cho QEMU `-nographic` hoặc Matplotlib Agg.

**Ubuntu terminal — cài đặt gợi ý cho Ubuntu 22.04/24.04:**

```bash
sudo apt-get update
sudo apt-get install -y build-essential gcc-riscv64-linux-gnu binutils-riscv64-linux-gnu qemu-system-misc python3 python3-venv python3-pip bc perl git
```

`qemu-system-misc` được job fuzzer Ubuntu 24.04 sử dụng. Job Linux Ubuntu 26.04 dùng tên `qemu-system-riscv`; không mặc định hai tên gói đều tồn tại trên mọi Ubuntu. Quan trọng là có executable `qemu-system-riscv64` đúng phiên bản. QEMU của kho Ubuntu cũ có thể thấp hơn 7.2; cần chọn nguồn gói/toolchain phù hợp thay vì bỏ kiểm tra phiên bản.

**Ubuntu terminal — kiểm tra:**

```bash
gcc --version
make --version
riscv64-linux-gnu-gcc --version
riscv64-linux-gnu-objdump --version
qemu-system-riscv64 --version
python3 --version
bc --version
perl --version
git --version
```

Sau khi clone, tạo môi trường riêng nếu cần test/plot:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r scripts/requirements-dev.txt
python3 -m pip check
clang-format --version
```

[requirements-dev.txt](scripts/requirements-dev.txt) yêu cầu pytest `>=8,<10`, clang-format `21.1.8`; [requirements-plot.txt](scripts/requirements-plot.txt) quy định Matplotlib `3.10.9`, NumPy theo phiên bản Python. Đây là cấu hình đề xuất của repo, **không phải** bộ phiên bản đã cài trong lần rà soát này. Không chạy `make fmt` chỉ để đọc README: target đó sửa mã nguồn.

| Công cụ | Phiên bản thực tế khi rà soát 15/12/2026 |
| --- | --- |
| Ubuntu | 22.04.5 LTS |
| GCC host / GNU Make | 11.4.0 / 4.3 |
| RISC-V GCC được Makefile tự chọn | `riscv64-unknown-elf-gcc` 10.2.0 |
| QEMU / Python / bc | 8.2.10 / 3.10.12 / 1.07.1 |
| pytest / NumPy / Matplotlib | 6.2.5 / 1.21.5 / 3.5.1 |
| clang-format hệ thống | 14.0.0; khác bản pin 21.1.8 |

Bộ đang cài chạy được các kiểm tra liệt kê ở mục 13–14, nhưng không chứng minh tương đương môi trường requirements. Cài đặt apt/pip mới: **NOT VERIFIED** trong đợt này; không thay đổi môi trường. Truy vấn apt-cache không đọc được cơ sở dữ liệu `/var/lib/dpkg/status` trong môi trường kiểm chứng giới hạn, nên chưa xác minh candidate của các gói Ubuntu tại máy này. `pip check` thực tế trả mã 1: `pynacl 1.5.0 requires cffi, which is not installed.`

<a id="clone"></a>
## 5. Clone repository và xác định phiên bản

**Ubuntu terminal:**

```bash
git clone --branch main --single-branch https://github.com/DoanCuong2401/HeDieuHanh.git
cd HeDieuHanh
git branch --show-current
git remote -v
git log -n 5 --oneline
git status --short --branch
git diff --check
```

Không clone lồng vào workspace đang mở. Với checkout hiện tại, chỉ dùng các lệnh kiểm tra từ `git branch` trở xuống. `main` có thể tiến triển sau ngày rà soát; ghi commit thực tế bằng `git rev-parse HEAD` khi báo cáo kết quả. Đợt này đã đối chiếu remote/branch/log/status, không thực hiện clone qua mạng, fetch, commit hoặc push.

<a id="quick-start"></a>
## 6. Bắt đầu nhanh — Quick Start

Sau cài đặt và clone ở mục 4–5, chạy từ gốc repository.

**Ubuntu terminal — build kernel thường, bảo đảm lỗi cố ý tắt:**

```bash
make -B kernel_patches/planted_bugs.o PLANTED_BUG_MASK=0
make -j2 kernel/kernel fs.img PLANTED_BUG_MASK=0
make qemu CPUS=3 PLANTED_BUG_MASK=0
```

**xv6 shell — chỉ nhập sau dấu nhắc `$` của guest:**

```text
ls
echo hello
forktest
```

Kỳ vọng `hello` và `fork test OK`. Thoát QEMU bằng **Ctrl-a**, thả phím, rồi **x**; không phải Ctrl-a và x đồng thời. `make qemu` bình thường dùng filesystem có thể ghi bền; adapter/demo Python dùng snapshot để tránh ghi thay đổi guest vào image gốc.

**Ubuntu terminal — chạy fuzzer trên kernel đối chứng, không bật lỗi cố ý:**

```bash
python3 -m fuzzer.kernel_campaign run --kbug-mask 0 --iters 3 --length 8 --seed 26134 --jobs 1 --timeout 10 --expect 0 --out /tmp/xv6-control-demo
cat /tmp/xv6-control-demo/summary.json
```

Thư mục đầu ra phải **chưa tồn tại**; chọn tên mới nếu đã chạy trước. Runner tự gọi `make fuzz-build PLANTED_BUG_MASK=0`, tạo image riêng, boot một hart và chạy `fuzzexec scenario`. Không nhập lệnh Python này vào xv6 shell. Đây là smoke campaign nhỏ, không thay thế regression hoặc chứng minh kernel không lỗi. Kết quả không phải lúc nào cũng giống số liệu của build khác.

<a id="cau-hinh"></a>
## 7. Các chế độ build và chạy

Nguồn cấu hình: [Makefile](Makefile), [runner.mk](fuzzer/runner.mk), [Xv6Runner](fuzzer/xv6_runner.py).

| Biến/cấu hình | Mặc định | Giá trị/phạm vi thực tế | Mục đích và phạm vi sử dụng |
| --- | --- | --- | --- |
| `TOOLPREFIX` | Tự dò | `riscv64-unknown-elf-`, `riscv64-elf-`, `riscv64-none-elf-`, `riscv64-linux-gnu-`, `riscv64-unknown-linux-gnu-` theo thứ tự | Chọn GCC/binutils; chạy thường |
| `QEMU` | `qemu-system-riscv64` | Executable tương thích, có thể ghi đè trên dòng lệnh make | `make qemu`; adapter có cấu hình `qemu_binary` riêng |
| `CPUS` | 3 | Makefile chuyển trực tiếp sang `-smp`; xv6 `NCPU=8` | Kernel thường; runner Python kiểm tra 1–8, adapter cố định 1 |
| `MIN_QEMU_VERSION` | 7.2 | Ngưỡng trong Makefile | Giữ nguyên; kiểm tra bằng `make check-qemu-version` |
| `PLANTED_BUG_MASK` | **0** | Bitmask 0–31 của năm fixture legacy | **Giữ 0 khi chạy thường**; harness bật riêng trên mock host |
| `KBUG_MASK` | **31 trong target `bug-build`** | Adapter chấp nhận 0–31; bit 0–4 tương ứng KB1–KB5 | Chỉ kernel lỗi cô lập, không dùng trong Quick Start |
| `kbug_mask` / `--kbug-mask` của chiến dịch `run` | **0** | 0: fuzzkernel đối chứng; 1–31: kernel lỗi riêng | Chạy thường phải giữ 0; khác mặc định của target `bug-build` |
| `TMPDIR`, `MPLCONFIGDIR` | Theo môi trường host | Thư mục scratch/cache ghi được | Thư viện Python dùng khi test hoặc plot; không phải biến build sanitizer |

- `make kernel/kernel fs.img`: kernel thường, poison/accounting; **không** có compiler tracing.
- `make fuzz-build`: kernel instrumented và executor riêng; fixture legacy bị ép mask 0, mã KB biên dịch thành nhánh tắt; bật shadow checks qua cờ build nội bộ.
- `bug-build`, `kernel_campaign evaluate` và replay record KB có thể build/chạy kernel lỗi; **không thuộc quy trình thường và không chạy trong đợt này**. Không dùng chúng để kiểm tra nhanh máy mới.
- `FUZZ_COVERAGE`, `KSAN_SHADOW` là macro được recipe gán cho các object cụ thể, không phải công tắc `SAN_*` cấp người dùng. `QEMU_EXTRA` không được Makefile đọc.

**Tránh object cũ:** đổi biến make không tự làm object lỗi thời. Để trở về kernel thường, chạy lại hai lệnh build đầu mục 6 và khởi động `make qemu`; không dùng binary lỗi có sẵn. Khi thay toolchain/cờ biên dịch hoặc cần build sạch, `make clean` rồi build lại là lựa chọn ở bản sao làm việc dùng riêng. **Lưu ý:** target clean xóa nhiều output, bao gồm binary [kernel/fuzzkernel](kernel/fuzzkernel) hiện được Git theo dõi; không chạy nếu cần giữ nguyên sản phẩm build hoặc thay đổi đang có. Đợt rà soát này build trong bản sao scratch, không clean workspace.

<a id="fuzzer"></a>
## 8. Hướng dẫn sử dụng System Call Fuzzer

### 8.1. Chương trình và đối số

Có hai CLI khác nhau; không hoán đổi mặc định của chúng.

| CLI | Đối số | Mặc định và ràng buộc |
| --- | --- | --- |
| `python3 -m fuzzer.fuzzer` | `--backend` | `simulation`; chỉ nhận `simulation` hoặc `qemu` |
| Như trên | `--iters`, `--seed`, `--length` | 1000 testcase, seed 0 là số nguyên, 32 thao tác; iters ≥ 0, length 0–4096 |
| Như trên | `--timeout` | 5.0 giây, hữu hạn và > 0; cho mỗi lần QEMU |
| Như trên | `--log` | `artifacts/coverage/simulation/cov_log.csv`; CSV **bị thay thế** mỗi lần |
| Như trên | `--out-dir` | `artifacts/reproducers/simulation`; JSON cũ được giữ, chọn tên mới khi trùng |
| `python3 -m fuzzer.kernel_campaign run` | `--kbug-mask` | 0; chạy đối chứng trong hướng dẫn này |
| Như trên | `--iters`, `--seed`, `--length` | 150, 26134, 24; iters và length > 0, length chịu giới hạn grammar 4096 |
| Như trên | `--jobs`, `--timeout` | `max(1, (os.cpu_count() or 2) // 2)`, 5.0; jobs > 0, timeout hữu hạn > 0 |
| Như trên | `--out` | Bắt buộc, thư mục chưa tồn tại |
| Như trên | `--expect` | Tùy chọn; `0` yêu cầu không có finding kernel, không chỉ không có lỗi KB |

Với backend QEMU của CLI tổng quát, luôn chỉ định đường dẫn output riêng; tên mặc định chứa `simulation` không tự đổi theo backend. Mỗi testcase là **một chuỗi syscall**, không phải một syscall. Tổng số lượt boot có thể lớn hơn `iters` vì minimizer/replay chạy thêm.

**Ubuntu terminal — ví dụ mô phỏng, không boot kernel:**

```bash
python3 -m fuzzer.fuzzer --backend simulation --iters 20 --seed 42 --log /tmp/xv6-simulation.csv --out-dir /tmp/xv6-simulation-cases
```

**Ubuntu terminal — kiểm tra boot/executor QEMU rỗng, không phải đo coverage có ý nghĩa:**

```bash
python3 -m fuzzer.fuzzer --backend qemu --iters 1 --length 0 --timeout 30 --log /tmp/xv6-qemu-boot.csv --out-dir /tmp/xv6-qemu-boot-cases
```

Chiến dịch `kernel_campaign run` lọc console I/O, một số read chắc chắn chặn và `kill(1)`. CLI tổng quát không áp dụng bộ lọc đó. Ngay cả chiến dịch có lọc vẫn có thể ghi đầy pipe rồi timeout hợp lệ; timeout không tự chứng minh lỗi kernel.

### 8.2. Grammar, seed và kiểm tra hợp lệ

[grammar.py](fuzzer/grammar.py) dùng PRNG riêng. Cùng seed, cấu hình và thứ tự gọi sẽ sinh lại cùng chuỗi. `generate()` làm mới mô hình FD nhưng tiếp tục PRNG; `reset()` tua lại seed.

| Thuộc tính | Hiện thực |
| --- | --- |
| Syscall | `open`, `read`, `write`, `close`, `pipe`, `fork`, `kill`, `sbrk` |
| Dạng operation | JSON `{"name": ..., "args": [...]}`; read `[fd,count]`, write `[fd,data,count]` |
| Boundary mặc định | `0, 1, -1, 16, 64, 4096, 65535` |
| Path / cờ open | `README`, `fuzz.tmp`; `0`, `1`, `2`, `0x202`, `0x602` |
| Mô hình FD | Bắt đầu 0,1,2; tối đa 16; theo quyền đọc/ghi và vòng đời close |
| Giới hạn wire | Tối đa 4096 thao tác, 131072 byte toàn input; text UTF-8 dưới 65536 byte |

**Ubuntu terminal — chỉ sinh JSON:**

```bash
python3 -m fuzzer.grammar --seed 26134 --length 3 --hex 0xffffffff
```

`--hex` có thể lặp lại để thêm boundary. API `validate_workload()` kiểm tra shape, số đối số, cờ open và phụ thuộc FD; nó giả định open/pipe thành công và chỉ mô hình hóa tiến trình cha sau fork. Điều này không bảo đảm syscall thật thành công hoặc không chặn. Encoder kiểm tra thêm kích thước wire; guest xác thực **toàn file** magic `XFU1`, opcode 1–8, count, text và trailing bytes trước khi chạy bất kỳ thao tác nào. Integer giữ 64 bit thấp trên wire, syscall nhận `int` xử lý theo ABI 32 bit của xv6.

### 8.3. Corpus, minimizer và replay bình thường

Hai chiến dịch hợp nhất coverage đã thấy để thống kê, nhưng **không chọn seed/corpus theo coverage mới**, không mutation queue, không nạp lại corpus cũ. CLI tổng quát lưu testcase đã giảm cho mỗi outcome ID mới; `kernel_campaign` lưu finding panic/warning, thống kê timeout riêng. Thư mục `cases/` là tập reproducer, chưa phải corpus tiến hóa theo coverage.

[minimizer.py](fuzzer/minimizer.py) thực sự thử xóa từng thao tác rồi các khối liên tiếp, chạy predicate và giữ định danh kết quả; có tùy chọn validity/failure-key guard. Không chỉ lưu chuỗi ngắn tùy ý. Không thu nhỏ đối số, không chứng minh tối ưu toàn cục. Candidate chưa được cache trong chiến dịch sẽ được thử bằng guest mới.

Replay một testcase **simulation vừa tạo** trên host:

```bash
bash scripts/replay_bug.sh /tmp/xv6-simulation-cases/case_000001.json
```

Chỉ dùng ví dụ này nếu file đã được sinh; số lượng/tên record phụ thuộc kết quả. [replay_bug.sh](scripts/replay_bug.sh) kiểm tra lại outcome simulation hoặc fixture EDU; **từ chối record QEMU**. Replay KB là một luồng khác có kernel lỗi riêng, không dùng script này và không nằm trong demo thường.

Để replay scenario QEMU không lỗi, hoặc chạy workload cố định có ý nghĩa, dùng API đã có:

**Ubuntu terminal — Python chạy trên host:**

```bash
python3 - <<'PY'
from fuzzer.xv6_runner import Xv6Runner
operations = [
    {"name": "open", "args": ["README", 0]},
    {"name": "read", "args": [3, 16]},
    {"name": "close", "args": [3]},
]
runner = Xv6Runner(timeout=30, runs_dir="/tmp/xv6-observations")
for _ in range(2):
    result = runner(operations)
    print(result.status, result.guest_exit, result.returns, len(result.coverage))
    assert result.status == "completed" and result.guest_exit == 0
PY
```

Mỗi lời gọi dùng guest/image mới. Đây là replay **testcase bình thường**, không phải tái hiện crash. Khi đọc record đã lưu của runner, lấy trường `operations`; không tự thay đổi `kbug_mask` theo record không rõ nguồn.

### 8.4. Đọc summary

| Trường | Ý nghĩa |
| --- | --- |
| `origin`, `coverage_kind` | `simulation/synthetic_labels` hoặc `qemu/selected_hook_transitions`; không trộn đơn vị |
| `iterations` / `config.iters` | Số scenario dự kiến; không bao gồm boot của giảm chuỗi/replay |
| `selected_hook_transitions`, `total_transitions` | Kích thước hợp các cặp PC quan sát; không phải % coverage |
| `synthetic_labels` | Nhãn trạng thái mô phỏng, không phải PC kernel |
| `unique_cases` | Outcome ID khác nhau; CLI tổng quát có thể tính cả timeout hoặc outcome mô phỏng |
| `statuses`, `hang_candidates` | Số lần theo trạng thái; hang candidates là nhóm timeout, không mặc nhiên là defect |
| `unique_defects`, `planted_defects_found` | Finding panic/warning đã gom nhóm; ID KB cần attribution, không phải đếm mọi panic thành lỗi độc lập |
| `returns`, `guest_exit`, `exit_code` | Kết quả syscall, trạng thái guest, trạng thái tiến trình QEMU: ba khái niệm khác nhau |
| `reproducible`, `absent_from_control` | Giữ cùng định danh trên các lần replay; đối chứng không có cùng failure ID, không nhất thiết đối chứng hoàn tất |

<a id="coverage"></a>
## 9. Kernel Coverage

[runner.mk](fuzzer/runner.mk) chỉ thêm `-fsanitize-coverage=trace-pc` cho bản sao **[sysproc.c](kernel/sysproc.c)** và **[sysfile.c](kernel/sysfile.c)**. Callback trong [fuzz_cov.c](kernel_patches/fuzz_cov.c) ghi return PC của vị trí compiler hook, không lấy `sepc` trong trap làm coverage. Các hàm filesystem, allocator, scheduler, driver được gọi từ syscall không tự trở thành instrumented.

Vòng đời mỗi operation: executor gọi control syscall 64 để bắt đầu → reset buffer của process-slot → ghi hook → kết thúc, export và ghi syscall return. Buffer tối đa **256 PC/operation**, bỏ trùng liên tiếp khi còn chỗ; khi đầy ghi số hit bị bỏ trong `dropped`. Reset tại vòng đời process tránh tái sử dụng trace/PID cũ; fork con không kế thừa trace đang hoạt động. Panic cố export prefix trước khi đóng băng UART.

- `KCOV_HIT`: PC giữ lại ngay lúc chạy; có ích nếu syscall không kết thúc.
- `KCOV_BEGIN`, `KCOV_PC`, `KCOV_END`: bản dump cuối; `KCOV_INVALID` là lỗi giao thức/bounds, adapter từ chối.
- Trace `complete` vẫn có thể thiếu hit do hết dung lượng; luôn đọc `dropped`.
- Host tạo **tập cặp PC kề nhau trong cùng process và operation**; không nối qua syscall hoặc process. Số PC giữ lại có thể chứa lặp, khác số địa chỉ PC duy nhất và khác số transitions duy nhất.

Không biết tổng số điểm/cạnh đủ điều kiện toàn kernel nên không có mẫu số để tính %. Môi trường export hỗ trợ một hart và một worker được theo dõi; multi-hart concurrent tracing, interrupt reentrancy chưa xác minh. Kernel thường có coverage **không khả dụng**, không được suy ra bằng 0 hay từ trap PC.

Regression giao thức: [test_coverage_scope.py](tests/test_coverage_scope.py), [test_runner_interfaces.py](tests/test_runner_interfaces.py), [test_fuzz_cov.c](tests/test_fuzz_cov.c). Host test dùng record tổng hợp, khác bằng chứng QEMU thật ở mục 14. Đã có [CSV đối chứng](artifacts/evaluation/seed26134/control/coverage.csv), [biểu đồ đối chứng](artifacts/evaluation/seed26134/control/coverage.png), [biểu đồ kernel lỗi kết hợp](artifacts/evaluation/seed26134/all/coverage.png). Dùng workload đọc README ở mục 8 để demo thường; không cần `covdemo`.

<a id="sanitizer"></a>
## 10. Memory Sanitizer và Memory Accounting

### 10.1. Poison của allocator trong kernel thường

[kalloc.c](kernel/kalloc.c) gọi [kcov_san.c](kernel_patches/kcov_san.c):

1. `kfree` điền trang **4096 byte** bằng `0xDF` trước khi công bố vào free list.
2. `kalloc` giữ allocator lock, kiểm tra poison trước khi theo liên kết free list và trước khi thay poison bằng giá trị `5`.
3. Bỏ qua prefix chứa liên kết free-list. Byte còn lại bị đổi sẽ ghi reason, page, offset/address, counters rồi panic `kcov_san: page integrity failure`.

Poison còn nguyên là bình thường; `kcov_san_scan` chỉ tìm byte poison trong vùng giới hạn, không phải sanitizer tổng quát. Kiểm tra này phát hiện một số **ghi sau free khi trang được tái cấp phát**, không phát hiện read-after-free, ghi đúng byte poison, hỏng prefix metadata hoặc lỗi đã bị lần free sau ghi đè. Không có instrumentation mọi load/store như ASan/KASAN.

### 10.2. Shadow checks trong fuzzkernel/bugkernel

[ksan_shadow.c](kernel_patches/ksan_shadow.c) theo dõi trạng thái trang để phát hiện double free; [pipe.c](kernel/pipe.c) khai báo kích thước object và redzone `0xFA` phía sau `struct pipe`. Redzone được kiểm tra khi free, không bao phủ mọi allocation hay mọi lần truy cập. Các kiểm tra có trong kernel đối chứng, không cần bật KB. Kernel thường không liên kết module shadow này; không gán khả năng double-free/redzone của fuzzkernel cho mọi build.

### 10.3. Accounting và giới hạn leak detector

| Cơ chế | Thống kê/ý nghĩa | Giới hạn |
| --- | --- | --- |
| Global `allocations`, `frees` | Tổng sự kiện thành công; free có cả boot `freerange` | Không đọc hai counter như snapshot giao dịch hoặc số object bị leak |
| Scope `kcov_san_task_begin/end` | So `allocated-freed` với `expected_delta` theo process đang chạy; mismatch cảnh báo | Không theo identity/ownership; allocation và free không liên quan có thể triệt tiêu |
| Generic resources | Có API alloc/free theo đơn vị tài nguyên | Cần hook rõ ràng; hiện chủ yếu kiểm tra trên host, không phải detector mọi tài nguyên xv6 |
| `ksan_leak_control` | So free-page count trước fork worker với sau wait/reap | Chỉ hợp lý khi guest một hart, không có workload nền gây nhiễu; không chỉ ra stack/owner của trang bị mất |

Scope không được lồng; ngân sách có thể âm hoặc cho phép giữ tài nguyên hợp lệ. Exit kết thúc scope sau dọn FD/cwd nhưng trước thu hồi page table/process về sau; vì vậy không bọc mọi syscall với ngân sách 0. Gọi allocation theo process thực thi không đồng nghĩa process sở hữu tài nguyên.

Các trường warning `task`, `pid`, `id`, `kind`, `allocated`, `freed`, `expected_delta`, `outstanding`, `excess_frees` mô tả chênh lệch sự kiện. Cảnh báo `WARNING page leak after scenario outstanding=N` là thiếu N trang so baseline, **không phải N object đã được truy vết nguyên nhân**.

### 10.4. Kiểm thử và false positive

[test_kcov_san.c](tests/test_kcov_san.c), [test_kcov_concurrency.c](tests/test_kcov_concurrency.c), [test_ksan_shadow.c](tests/test_ksan_shadow.c) kiểm tra poison mismatch, bounds, accounting đúng/sai ngân sách, concurrency host và shadow/redzone. Harness dùng allocator/mock/panic được bắt trên host; không bật lỗi QEMU. Đợt rà soát chạy đạt cả 6 cấu hình harness, gồm mock-enabled; không phải 5 cấu hình như một số tài liệu cũ.

[Đối chứng lưu sẵn](artifacts/evaluation/seed26134/control/summary.json) có 150 scenario, không finding; điều này là bằng chứng hữu hạn về không cảnh báo sai trong tập đã chạy, **không chứng minh false-positive rate bằng 0 ở mọi workload**. Panic trong test cô lập được kỳ vọng và bắt có kiểm soát; panic khi chạy kernel thường phải điều tra, không tự gọi là “test sanitizer thành công”. EDU001–EDU005 chỉ mô phỏng poison, bounds, duplicate release, arithmetic và resource imbalance trên dữ liệu host sở hữu.

<a id="tich-hop"></a>
## 11. Vận hành tích hợp toàn hệ thống

Luồng chạy thường: chọn mask 0 → grammar sinh scenario → lọc một số thao tác không phù hợp → guest mới → executor xác thực input → syscall đồng thời đi qua coverage hook và allocator checks → host phân loại status, hợp coverage, lưu CSV/JSON. Timeout cần đọc operation cuối và console trước khi kết luận lỗi.

Để chạy demo tích hợp có kiểm tra marker, hash disk, coverage và fixture host riêng:

**Ubuntu terminal:**

```bash
python3 scripts/demo_reliability.py --run --output-dir /tmp/xv6-safe-demo
```

[demo_reliability.py](scripts/demo_reliability.py) build mask 0, chạy kernel thường ba hart với `ls`, `echo hello`, `forktest`, `usertests -q`; tiếp theo ba workload cố định trên fuzzkernel một hart; cuối cùng fixture EDU, minimization và replay host. Fixture được gắn nhãn synthetic, không cộng vào kernel coverage. Đây **không phải chiến dịch fuzz ngẫu nhiên** hoặc tìm crash mới.

`--run` là bắt buộc; `--skip-build` chỉ dùng với binary mask-zero đã chuẩn bị; `--skip-measured` nghĩa là không đo coverage, không phải đo được 0. Timeout mặc định: `--normal-timeout 300`, `--coverage-timeout 30`. Demo dùng snapshot và kiểm tra image gốc không đổi trong pha chạy; build trước đó vẫn có thể thay đổi output build. Không chạy demo vào thư mục repo nếu yêu cầu chỉ sửa README: dùng bản sao scratch để build và output ngoài repo như cách rà soát lần này.

<a id="phan-tich"></a>
## 12. Phân tích log và xử lý kết quả

### 12.1. Thu log chạy thường

**Ubuntu terminal — sau build bình thường:**

```bash
python3 -m fuzzer.qemu_runner 'echo hello' forktest --timeout 30 > /tmp/xv6-normal.json
cat /tmp/xv6-normal.json
```

CLI trả JSON gồm console `stdout`, `exit_code`, `pcs`, `timed_out`. `pcs` ở runner thấp tầng có thể là trap PC chẩn đoán, **không dùng làm coverage**. CLI này trả lỗi theo timeout/QEMU exit, không thay cho kiểm tra marker guest hoặc panic trong console. Để lưu đầy đủ `RunResult` của adapter, dùng `runs_dir` như ví dụ mục 8; record có `stdout`, operation, returns, traces và provenance.

### 12.2. Đọc dữ liệu có sẵn

| Bằng chứng | Cách đọc |
| --- | --- |
| [usertests.log](artifacts/logs/completion/usertests.log), [crash.log](artifacts/logs/completion/crash.log) | Marker cuối và `exit=0`; đọc context, không chỉ tìm từ “panic” rời rạc |
| [demo.log](artifacts/logs/completion/demo.log) | Pha normal, ba workload measured, EDU gắn nhãn và summary PASS |
| [evaluation.json](artifacts/evaluation/seed26134/evaluation.json) | Kết quả tổng hợp đối chứng/single-defect/combined |
| [control/summary.json](artifacts/evaluation/seed26134/control/summary.json) | Cấu hình, hash kernel, statuses, coverage, hang candidates |
| [control/iterations.csv](artifacts/evaluation/seed26134/control/iterations.csv) | Status, operation count, transitions mới, dropped PC, diagnostic mỗi ca |
| [KB1.json](artifacts/evaluation/seed26134/KB1/cases/KB1.json) | Original/reduced operations, failure ID, replay và attribution; chỉ đọc trong demo thường |
| [KB1.minimized.log](artifacts/evaluation/seed26134/KB1/logs/KB1.minimized.log) | Console kernel lỗi đã lưu; không phải log chạy thường |

Không có `san_log_parser.py` hoặc `san_summary.py`. Parser KCOV thật là `parse_coverage()` và `classify_result()` trong [xv6_runner.py](fuzzer/xv6_runner.py), nhận **chuỗi console**; không có CLI parser độc lập. Dùng `json`/`csv` chuẩn để đọc summary, không đưa raw console hay JSON vào plotter CSV.

**Ubuntu terminal — đọc summary và vẽ lại dữ liệu lưu sẵn:**

```bash
python3 -m json.tool artifacts/evaluation/seed26134/control/summary.json
python3 scripts/plot_coverage.py --input artifacts/evaluation/seed26134/control/coverage.csv --output /tmp/xv6-control-coverage.png
```

[plot_coverage.py](scripts/plot_coverage.py) cần `total_cov_edges` và đúng một cột `iter`/`workload_index`; nếu có cả hai, chọn `--index-column iter` hoặc `--index-column workload_index`. Cột count là số nguyên uint64 không âm, index tăng nghiêm ngặt và cumulative count không giảm. `origin`/`coverage_kind` phải cùng tồn tại, tương thích và không đổi nguồn giữa các dòng. Dữ liệu thiếu cả hai bị gắn nguồn chưa xác minh; metadata tự khai không thay raw evidence. Plotter không nội suy số liệu thiếu hoặc sửa dữ liệu sai để tạo đường tăng đẹp.

Demo mới sinh các nhóm logs, coverage, fixtures, reproducers, replay, reports cùng run ID dưới output-dir. Summary JSON ánh xạ các đường dẫn. **Các thư mục run được nhắc trong tài liệu cũ không nhất thiết được lưu trên nhánh hiện tại**; cây mục 3 chỉ liệt kê dữ liệu hiện tồn tại. Không coi đường dẫn trong console cũ là liên kết tới một artifact chắc chắn có thật.

<a id="kiem-thu"></a>
## 13. Kiểm thử tự động / Regression tests

Mọi lệnh dưới đây chạy ở **Ubuntu terminal**. Với yêu cầu không đụng output repo, thực hiện trong bản sao scratch. `test-xv6.py` có thể tạo lại filesystem và ghi output khi thất bại; crash regression chủ động ngắt QEMU để kiểm tra phục hồi filesystem, không phải fault injection KB.

| Kiểm tra | Lệnh thực tế | Dấu hiệu đạt / phạm vi |
| --- | --- | --- |
| Phụ thuộc Python | `python3 -m pip check` | `No broken requirements found`; lần này **không đạt**, thiếu cffi của pynacl |
| Python tests | `python3 -m pytest tests/ -q -p no:cacheprovider` | Đợt này 77 passed; phần runner/demo có mock, không thay QEMU thật |
| Host C + UBSan | `python3 scripts/check_kernel_hooks.py` | PASS cho 6 cấu hình; mock-enabled chỉ chạy host |
| Build | `make -j2 kernel/kernel fs.img fuzz-build PLANTED_BUG_MASK=0` | Mã thoát 0; với object cũ phải reset fixture object như mục 6 |
| Phiên bản QEMU | `make check-qemu-version` | Mã thoát 0 nếu thỏa ngưỡng |
| Smoke đối chứng | Lệnh `kernel_campaign run` mask 0 ở mục 6 | `completed=3`, không finding trong lần này; không kết luận từ timeout đơn lẻ |
| Workload instrumented | Python open/read/close ở mục 8 | `completed`, guest exit 0, ordered returns đủ 3 thao tác |
| Quick usertests tự động | `python3 test-xv6.py -q usertests` | `ALL TESTS PASSED`; lệnh script này chưa chạy lại, đã chạy workload tương đương qua runner |
| Full usertests | `python3 test-xv6.py usertests` | Log lưu sẵn có `ALL TESTS PASSED`, `exit=0`; **NOT VERIFIED** chạy lại full lần này |
| Phục hồi filesystem | `python3 test-xv6.py crash` | Từng test `OK`, log lưu sẵn `exit=0`; **NOT VERIFIED** chạy lại lần này |
| Plot dữ liệu thật đã lưu | Lệnh plot mục 12 | Mã thoát 0, tạo PNG ngoài repo; không chạy lại chiến dịch lỗi |
| Vệ sinh diff | `git diff --check` | Không báo lỗi whitespace |

[Workflow](.github/workflows/test.yml) gồm Linux Ubuntu 26.04 (format, build, usertests, crash), fuzzer Ubuntu 24.04 (Python/C, build, demo, **evaluate kernel lỗi cô lập**, replay, upload `fuzzer-evidence`) và macOS (build). CI có định nghĩa không đồng nghĩa CI đã xanh: [báo cáo](artifacts/reports/completion_26134.md) ghi job fuzzer chưa chạy trên GitHub. Đợt này không truy vấn/chạy GitHub Actions. Không dùng toàn bộ CI như một lệnh smoke an toàn vì có pha lỗi cô lập và `make fmt` sửa nguồn.

<a id="ket-qua"></a>
## 14. Kết quả thực nghiệm

### 14.1. Xác minh lại khi sửa README, 15/12/2026

Dùng bản sao các file được Git theo dõi tại commit `186c456` trong scratch ngoài repo; mọi build, testcase, cache và PNG mới ở scratch, không sửa artifact/log có sẵn. Scratch không có metadata Git nên `environment.commit` của chiến dịch trả `not a git checkout`; nguồn copy được xác định từ checkout gốc, không phải runner tự xác nhận commit. Kết quả dưới đây được ghi từ lệnh chạy trong phiên rà soát, **không có log mới được thêm vào repo**.

| Thao tác | Quan sát thực tế |
| --- | --- |
| Build kernel thường, fs.img, fuzz-build mask 0 | Thành công, mã thoát 0 |
| Kernel thường, 3 hart, snapshot qua `run_qemu` | `ls`, `echo hello`, `forktest`, `usertests -q`; QEMU exit 0, không timeout/panic, có `fork test OK` và `ALL TESTS PASSED` |
| Python suite | **77 passed**; không công bố số subtests vì môi trường này không cài pytest-subtests |
| C harness | **6/6 PASS**, gồm poison/accounting, exporter, concurrency, shadow và hai cấu hình fixture |
| Concurrency harness host | 4 thread, tổng 512 cặp allocation/free; không mô phỏng scheduler/hart xv6 |
| Simulation seed 42, 20 testcase | **84 synthetic labels, 2 outcome tổng hợp**; không phải lỗi kernel |
| QEMU testcase rỗng | 1 iteration, **0 transitions, 0 outcome**; chỉ kiểm tra boot/executor |
| QEMU open/read/close, mask 0 | `completed`, QEMU exit 0, guest exit 0; returns `(3,16,0)`; **3 traces, 41 retained PC, 30 transitions, dropped=0** |
| Campaign mask 0, seed 26134, 3 ca × 8 thao tác sinh ban đầu, 1 job | **3 completed, 30 transitions, 0 hang candidate, 0 finding**; thao tác thực thi có thể ít hơn sau lọc |
| Replay simulation | Outcome `fork_then_negative_sbrk` được giữ khi replay record vừa tạo; không chạy kernel |
| Plot CSV đối chứng lưu sẵn / kiểm tra QEMU version | Thành công |
| `pip check` | Không đạt: pynacl thiếu cffi; không tự sửa môi trường |

### 14.2. Bằng chứng lịch sử đã lưu trong repository

| Nguồn | Kết quả đọc được | Giới hạn diễn giải |
| --- | --- | --- |
| [Full usertests](artifacts/logs/completion/usertests.log) | `ALL TESTS PASSED`, `exit=0` | Log có sẵn; không gán cho lần chạy hiện tại |
| [Crash regression](artifacts/logs/completion/crash.log) | Các pha phục hồi `OK`, `exit=0` | Không phải tái hiện KB |
| [Demo thường](artifacts/logs/completion/demo.log) | forktest/usertests đạt; cumulative transitions **30 → 37 → 39**, dropped=0; summary PASS | Ba workload cố định, không coverage-guided fuzzing |
| [Control seed26134](artifacts/evaluation/seed26134/control/summary.json) | 150 ca, length 24 trước lọc; **124 completed, 26 timeout, 65 transitions**, 15 hang candidates, không finding | Timeout do pipe có thể hợp lệ; không phải 150 ca đều hoàn tất |
| [Combined seed26134](artifacts/evaluation/seed26134/all/summary.json) | 150 ca: **48 completed, 59 kernel_panic, 41 sanitizer_warning, 2 timeout**, **67 transitions** | Kernel được cài lỗi; số panic không bằng số defect độc lập |
| [seed1-all](artifacts/evaluation/seed1-all/summary.json) / [seed2-all](artifacts/evaluation/seed2-all/summary.json) | Tìm 5 / 4 ID KB; seed 2 thiếu KB4 | Không bảo đảm mọi seed đều tìm đủ lỗi |

Bảng sau theo **các campaign single-defect**, đối chiếu [defects.md](artifacts/evaluation/seed26134/defects.md), summary và record từng lỗi. Replay là kết quả lưu sẵn của cả input gốc và input đã giảm; không phải kết quả chạy lại trong đợt sửa README.

| ID | Lỗi cài sẵn / diagnostic chính | Ca đầu | Thao tác gốc → giảm | Replay và bằng chứng |
| --- | --- | --- | --- | --- |
| KB1 | Use-after-free / `kcov_san: page integrity failure` | 79 | 22 → 4 | 3/3; [record](artifacts/evaluation/seed26134/KB1/cases/KB1.json) |
| KB2 | Heap overflow pipe / `ksan: heap buffer overflow` | 3 | 19 → 3 | 3/3; [record](artifacts/evaluation/seed26134/KB2/cases/KB2.json) |
| KB3 | Double free / `ksan: double free` | 1 | 21 → 3 | 3/3; [record](artifacts/evaluation/seed26134/KB3/cases/KB3.json) |
| KB4 | Read length overflow / `log_write outside of trans` | 111 | 19 → 3 | 3/3; [record](artifacts/evaluation/seed26134/KB4/cases/KB4.json) |
| KB5 | Thiếu free khi open lỗi / `WARNING page leak` | 4 | 20 → 1 | 3/3; [record](artifacts/evaluation/seed26134/KB5/cases/KB5.json) |

**Điểm cần tránh gộp nhầm:**

- [Combined KB1](artifacts/evaluation/seed26134/all/cases/KB1.json) xuất hiện ở ca **31**, giảm **22 → 6**, khác single-defect ở ca 79, 22 → 4. Báo cáo tổng hợp dùng số liệu single-defect, không đại diện mọi campaign.
- KB2 đối chứng trong record có trạng thái **timeout**, không có failure ID panic tương ứng. `absent_from_control=true` không có nghĩa đối chứng luôn `completed`.
- KB5 input gốc báo thiếu **3 trang**, input giảm báo **1 trang**. Failure identity chuẩn hóa số đếm; không yêu cầu diagnostic byte-identical như fixture EDU.
- Artifact evaluation ghi `environment.commit="not a git checkout"`, có hash kernel và QEMU **10.2.1**. Báo cáo ghi nền `6bd625d`, Python **3.14.4**, RISC-V GCC **14.2.0**; không thể tự gán các binary/log đó cho đúng commit HEAD hiện tại chỉ từ metadata này.
- [fuzzer/README.md](fuzzer/README.md) và [DEMO.md](scripts/DEMO.md) chứa nhiều mốc test cũ (35/52/61/70 tests, 5 harness). Không cộng hoặc coi chúng là kết quả mới; script hiện có 6 cấu hình và lần này có 77 tests.

<a id="ma-tran"></a>
## 15. Ma trận hoàn thiện yêu cầu R01–R11

**Không có bản đề bài gốc trong repo.** Các nhãn dưới đây là ánh xạ làm việc từ README cũ, mã nguồn và [báo cáo](artifacts/reports/completion_26134.md), không phải trích nguyên văn yêu cầu chính thức. Báo cáo chỉ nhóm R01–R04 và R05–R06, nên ranh giới từng mục phải được xác nhận khi nghiệm thu. “Verified” dưới đây chỉ áp dụng phạm vi nêu trong hàng, không chứng nhận toàn bộ mục tiêu rộng hơn. R07–R08 được tài liệu cũ xem là yêu cầu mở rộng.

| ID | Requirement | Implementation | Evidence | Status |
| --- | --- | --- | --- | --- |
| R01 | Nền xv6 build/chạy và regression | Kernel thường, QEMU, usertests | Build mask 0 lần này; [usertests.log](artifacts/logs/completion/usertests.log) | Implemented and verified |
| R02 | Sinh syscall scenario có seed/grammar | 8 syscall, mô hình FD, wire validation | [grammar.py](fuzzer/grammar.py), [test_grammar.py](tests/test_grammar.py), 77-test suite | Implemented and verified |
| R03 | Thu kernel coverage | Hook hai file, buffer giới hạn, export và transitions | [fuzz_cov.c](kernel_patches/fuzz_cov.c), QEMU open/read/close và [CSV](artifacts/evaluation/seed26134/control/coverage.csv) | Partially implemented |
| R04 | Memory sanitizer | Poison allocator, shadow và pipe redzone trong fuzzkernel | [kcov_san.c](kernel_patches/kcov_san.c), [ksan_shadow.c](kernel_patches/ksan_shadow.c), 6 harness PASS | Partially implemented |
| R05 | Phát hiện năm lỗi cài sẵn | KB1–KB5 trong kernel riêng, không phải lỗi chưa biết | [defects.md](artifacts/evaluation/seed26134/defects.md); báo cáo chờ xác nhận tiêu chí; không chạy lại KB | Implemented but not fully verified |
| R06 | Lưu và giảm reproducer | Reducer xóa chuỗi, giữ failure ID, không giảm đối số | [minimizer.py](fuzzer/minimizer.py), [cases KB1](artifacts/evaluation/seed26134/KB1/cases/KB1.json); tiêu chí R05–R06 chưa chốt | Implemented but not fully verified |
| R07 | Leak detection mở rộng | So free-page baseline quanh worker | [ksan_shadow.c](kernel_patches/ksan_shadow.c), [KB5](artifacts/evaluation/seed26134/KB5/cases/KB5.json); không identity/owner | Partially implemented |
| R08 | Accounting và kiểm tra false positive | Scope/budget, host harness, control 150 ca | [test_kcov_san.c](tests/test_kcov_san.c), [control summary](artifacts/evaluation/seed26134/control/summary.json); chưa tổng quát mọi resource | Partially implemented |
| R09 | Demo tích hợp | Có workflow demo thường và log PASS; đã chạy lại demo an toàn end-to-end | [demo script](scripts/demo_reliability.py), [demo.log](artifacts/logs/completion/demo.log), [kiểm tra bổ sung](#chay-tung-yeu-cau) | Implemented and verified |
| R10 | Số liệu và biểu đồ coverage | CSV có provenance, validator và PNG | [plotter](scripts/plot_coverage.py), [PNG](artifacts/evaluation/seed26134/control/coverage.png); vẽ lại thành công | Implemented and verified |
| R11 | Replay có kiểm tra | Replay host được chạy lại; QEMU KB có record 3/3 và đối chứng | [replay script](scripts/replay_bug.sh), [record KB3](artifacts/evaluation/seed26134/KB3/cases/KB3.json); không chạy lại kernel lỗi | Implemented but not fully verified |

Coverage-guided corpus selection/mutation: **Not implemented**. Không tự gán phần còn thiếu này cho một R-ID nếu chưa có đề gốc. Không quy đổi bảng thành tỷ lệ % hoàn thiện.

<a id="chay-tung-yeu-cau"></a>
### 15.1. Cách chạy và đánh giá từng yêu cầu trên terminal

Các hướng dẫn R01–R11 dưới đây dùng **ánh xạ làm việc trong bảng mục 15**, không thay thế đề bài gốc còn thiếu. Mỗi mục phân biệt **chạy kiểm tra mới** và **đọc bằng chứng lịch sử**. Một kiểm tra nhỏ đạt không tự nâng trạng thái nghiệm thu của cả yêu cầu.

**Xác minh phần hướng dẫn bổ sung:** đã chạy thành công cả 11 khối R01–R11 trên bản sao scratch của mã nguồn hiện tại (`main@a0ac0c7`, sau commit README đầu tiên), cùng môi trường Ubuntu 22.04/QEMU 8.2.10 ở mục 4. Có 12 grammar tests, 14 minimizer tests, 9 fixture/replay tests đạt; 6 C harness đạt; demo end-to-end báo `[summary] status=PASS`; replay workload QEMU thường đạt 2/2. R05 và R07 chỉ đọc artifact, không chạy lại lỗi KB. Đây là đợt kiểm tra bổ sung, không phải chạy lại toàn bộ 77 Python tests của mục 14; log/output mới chỉ ở scratch, không thêm vào repository.

**Chuẩn bị một lần — Ubuntu terminal, tại gốc repository:**

```bash
# Nếu đã tạo venv theo mục 4, kích hoạt trước khi chạy các bước dưới.
XV6_CHECK_DIR=$(mktemp -d /tmp/xv6-check.XXXXXX)
export XV6_CHECK_DIR
printf 'Thu muc ket qua: %s\n' "$XV6_CHECK_DIR"
```

Giữ cùng terminal để biến này tồn tại. Mỗi lần chạy lại R08, dùng thư mục kết quả mới vì campaign không ghi đè thư mục đã có. **Các lệnh build/test có thể tạo output và cache trong checkout**; nếu cần giữ nguyên workspace, chạy tại bản sao dùng riêng. Chỉ việc sửa tài liệu lần này mới bị giới hạn ở README, không có nghĩa các lệnh hướng dẫn là read-only.

| Cách đọc kết quả | Ý nghĩa |
| --- | --- |
| `PASS Rxx` trong ví dụ Python bên dưới | Do chính đoạn kiểm tra minh bạch trong README in sau khi các `assert` đạt; không phải CLI có sẵn của project |
| `OK` của unittest / `PASS <tên>` của C harness | Kiểm tra host đạt, chưa chứng minh QEMU thật đạt |
| `AssertionError`, `FAILED`, `FAIL`, UBSan lỗi ngoài chẩn đoán được harness bắt, hoặc command exit khác 0 | Bước kiểm tra không đạt; đọc lỗi và context, không tiếp tục gọi toàn yêu cầu là đạt |
| Thiếu toolchain, module, executable, log hoặc timeout hạ tầng | **NOT VERIFIED** cho bước phụ thuộc đó; không kết luận implementation sai hoặc đạt |
| Panic/warning trong console kernel thường | Không đạt bước chạy thường, cần điều tra; khác panic mô phỏng đã được bắt trong harness |

Sau **từng lệnh** muốn kiểm tra mã thoát, nhập ngay `echo $?` trong Ubuntu terminal: `0` nghĩa là lệnh vừa chạy thành công theo tiêu chí của lệnh đó, số khác 0 là thất bại. Không chờ chạy thêm lệnh khác rồi mới đọc `$?`. Không chỉ dựa vào exit 0 của QEMU: cần marker/status guest và các kiểm tra bên dưới. Các khối “kết quả” chỉ trích marker hoặc giá trị ổn định, không giả lập toàn bộ console.

| Yêu cầu | Đi tới hướng dẫn |
| --- | --- |
| R01 | [Build, boot và usertests](#chay-r01) |
| R02 | [Grammar và seed](#chay-r02) |
| R03 | [Coverage QEMU thật](#chay-r03) |
| R04 | [Sanitizer harness](#chay-r04) |
| R05 | [Đọc bằng chứng năm lỗi cài sẵn](#chay-r05) |
| R06 | [Minimizer và reproducer](#chay-r06) |
| R07 | [Page leak accounting](#chay-r07) |
| R08 | [Đối chứng và false positive](#chay-r08) |
| R09 | [Demo tích hợp](#chay-r09) |
| R10 | [CSV và biểu đồ](#chay-r10) |
| R11 | [Replay có kiểm tra](#chay-r11) |

<a id="chay-r01"></a>
### 15.2. R01 — Build, boot và regression kernel thường

**Ubuntu terminal — chạy mới, fault injection tắt:**

```bash
make -B kernel_patches/planted_bugs.o PLANTED_BUG_MASK=0
make -j2 kernel/kernel fs.img fuzz-build PLANTED_BUG_MASK=0
make check-qemu-version
python3 - <<'PY'
from fuzzer.qemu_runner import run_qemu
r = run_qemu(["ls", "echo hello", "forktest", "usertests -q"], timeout=300, cpus=3)
print(r.stdout)
assert r.exit_code == 0 and not r.timed_out, "QEMU loi hoac timeout"
assert "panic:" not in r.stdout, "Kernel thuong bi panic"
assert "fork test OK" in r.stdout, "forktest chua dat"
assert "ALL TESTS PASSED" in r.stdout, "usertests chua dat"
print("PASS R01: QEMU normal, forktest va quick usertests")
PY
```

**Đạt bước này:** build exit 0; console chứa `fork test OK`, `ALL TESTS PASSED`, cuối cùng `PASS R01: QEMU normal, forktest va quick usertests`. Test bảo vệ có thể in `usertrap()` rồi `OK`; không đồng nghĩa kernel panic.

**Không đạt:** compiler/linker lỗi, thiếu marker, `panic:`, timeout hoặc `AssertionError`. Thiếu môi trường là NOT VERIFIED. Đây là quick usertests; muốn full/regression phục hồi, xem các lệnh riêng ở mục 13. Không nhập lệnh nào vào xv6 shell: Python tự gửi command tới guest và thoát QEMU snapshot.

<a id="chay-r02"></a>
### 15.3. R02 — Grammar, seed và kiểm tra scenario

**Ubuntu terminal — host tests, không boot QEMU:**

```bash
python3 -m unittest discover -s tests -p 'test_grammar.py' -v
python3 -m fuzzer.grammar --seed 26134 --length 3 --hex 0xffffffff
```

**Đạt:** unittest kết thúc `OK`; lệnh thứ hai xuất JSON gồm 3 operation. Với mã và cấu hình này, output đã quan sát là:

```json
[{"args":[],"name":"pipe"},{"args":[4],"name":"close"},{"args":[1,"fuzz",0],"name":"write"}]
```

**Không đạt:** unittest `FAIL`/`ERROR`, CLI từ chối cấu hình hợp lệ hoặc JSON không đúng số operation. Không dùng seed khác rồi bắt buộc output giống mẫu này. Grammar test đạt không bảo đảm mọi boundary syscall thật không chặn.

<a id="chay-r03"></a>
### 15.4. R03 — Coverage trên QEMU thật, kernel đối chứng

Thực hiện build ở R01 trước. **Ubuntu terminal:**

```bash
python3 - <<'PY'
from fuzzer.xv6_runner import Xv6Runner
ops = [{"name": "open", "args": ["README", 0]},
       {"name": "read", "args": [3, 16]},
       {"name": "close", "args": [3]}]
r = Xv6Runner(build=False, timeout=30)(ops)
print("status=", r.status, "qemu_exit=", r.exit_code, "guest_exit=", r.guest_exit)
print("returns=", r.returns)
print("traces=", len(r.traces), "transitions=", len(r.coverage),
      "dropped=", sum(t.dropped for t in r.traces))
assert r.status == "completed" and r.exit_code == 0 and r.guest_exit == 0
assert r.returns == ((0, 3), (1, 16), (2, 0))
assert len(r.traces) == 3 and all(t.complete and t.dropped == 0 for t in r.traces)
assert r.origin == "qemu" and r.coverage_kind == "selected_hook_transitions"
assert len(r.coverage) > 0, "Khong quan sat duoc selected-hook transitions"
print("PASS R03: selected-hook coverage tu QEMU that")
PY
```

**Đạt:** `status= completed`, hai exit bằng 0, returns `((0, 3), (1, 16), (2, 0))`, 3 complete traces, dropped 0, transitions > 0 và `PASS R03`. Build đã rà soát có **30 transitions**; script cố ý không ép đúng 30 vì địa chỉ/số hook có thể đổi theo toolchain.

**Không đạt bước này:** status khác completed, thiếu trace/return, trace bị drop, giao thức invalid hoặc coverage rỗng. Build normal không export tracing; phải dùng fuzzkernel như adapter. Dù đạt, phạm vi vẫn chỉ hai file, không đạt mục tiêu coverage toàn kernel nếu đề yêu cầu rộng hơn.

<a id="chay-r04"></a>
### 15.5. R04 — Poison, shadow và kiểm tra allocator

**Ubuntu terminal — host C harness, không bật lỗi trong QEMU:**

```bash
python3 scripts/check_kernel_hooks.py
```

**Các marker đạt của script hiện tại:**

```text
PASS kcov_san
PASS fuzz_cov
PASS concurrency
PASS ksan_shadow
PASS fixtures_disabled
PASS fixtures_mock_enabled
```

**Đạt:** đủ 6 marker, exit 0. Harness kiểm tra cả tình huống poison/shadow sai và bắt panic mock được kỳ vọng; `fixtures_mock_enabled` là **host mock**, không phải kernel lỗi đang chạy. Các dòng `all tests passed`/`disabled mode passed` có thể xen giữa marker.

**Không đạt:** thiếu marker, compiler lỗi, assert/UBSan không được xử lý, script exit khác 0. PASS không có nghĩa có sanitizer mọi load/store hoặc đã phát hiện mọi use-after-free. R01 là kiểm tra thêm kernel thường không bị panic trên workload bình thường.

<a id="chay-r05"></a>
### 15.6. R05 — Kiểm tra bằng chứng năm lỗi cài sẵn

**Chỉ đọc artifact đã lưu**, không chạy `evaluate`, không bật KB. **Ubuntu terminal:**

```bash
python3 - <<'PY'
import json
from pathlib import Path
base = Path("artifacts/evaluation/seed26134")
evaluation = json.loads((base / "evaluation.json").read_text())
expected = {f"KB{i}" for i in range(1, 6)}
assert evaluation["pass"] is True and evaluation["control_defects"] == 0
assert set(evaluation["found_in_isolation"]) == expected
assert set(evaluation["found_in_combined_kernel"]) == expected
for name in sorted(expected):
    r = json.loads((base / name / "cases" / f"{name}.json").read_text())
    assert r["origin"] == "qemu" and name in r["planted_defects"]
    assert r["replay"]["reproducible"] and r["replay"]["absent_from_control"]
    print(name, "record=OK", "status=" + r["status"])
print("PASS R05: bang chung luu san du KB1-KB5; KHONG chay lai kernel loi")
PY
```

**Đạt việc kiểm tra artifact:** đủ KB1–KB5, KB1–KB4 là `kernel_panic`, KB5 là `sanitizer_warning`, cuối cùng `PASS R05`. Không gán kết quả này thành “vừa tìm được 5 lỗi” hoặc xác minh authenticity của raw log chỉ bằng JSON.

**Không đạt việc kiểm tra artifact:** ID thiếu, không replay được theo record, evaluation không PASS hoặc còn finding trên đối chứng. Thiếu file/JSON sai là thiếu hoặc lỗi bằng chứng; **chạy lại kernel lỗi vẫn NOT VERIFIED**. Tiêu chí nghiệm thu R05 còn chờ xác nhận như bảng mục 15.

<a id="chay-r06"></a>
### 15.7. R06 — Minimizer và testcase đã giảm

**Ubuntu terminal — chạy reducer unit tests rồi đọc reproducer thật đã lưu:**

```bash
python3 -m unittest discover -s tests -p 'test_minimizer.py' -v
python3 - <<'PY'
import json
from pathlib import Path
base = Path("artifacts/evaluation/seed26134")
for i in range(1, 6):
    name = f"KB{i}"
    r = json.loads((base / name / "cases" / f"{name}.json").read_text())
    assert r["original_length"] == len(r["original_operations"])
    assert r["minimized_length"] == len(r["operations"]) < r["original_length"]
    assert r["replay"]["reproducible"] and r["replay"]["absent_from_control"]
    print(f'{name}: {r["original_length"]} -> {r["minimized_length"]}')
print("PASS R06: unit tests doc lap; record giam chuoi co replay luu san")
PY
```

**Đạt hai bước:** unittest `OK`; các record single-defect in `KB1: 22 -> 4`, `KB2: 19 -> 3`, `KB3: 21 -> 3`, `KB4: 19 -> 3`, `KB5: 20 -> 1`. Script chỉ kiểm tra record và metadata replay, không tự chạy lại các syscall lỗi. Unit tests mới là phần thực thi reducer trong bước này.

**Không đạt:** unit tests FAIL, length sai, chuỗi không giảm hoặc metadata không giữ failure identity. Chuỗi ngắn hơn mà không giữ cùng lỗi chưa đủ đạt; đọc record không chứng minh tối ưu toàn cục hoặc thu nhỏ đối số.

<a id="chay-r07"></a>
### 15.8. R07 — Page leak accounting có giới hạn

Chạy C harness R04 để kiểm tra logic shadow/accounting trên host. Sau đó **Ubuntu terminal — chỉ đọc bằng chứng KB5:**

```bash
python3 - <<'PY'
import json
from pathlib import Path
r = json.loads(Path("artifacts/evaluation/seed26134/KB5/cases/KB5.json").read_text())
assert r["status"] == "sanitizer_warning"
assert r["replay"]["reproducible"] and r["replay"]["absent_from_control"]
for key in ("original_operations", "operations"):
    evidence = r["replay"][key]
    assert evidence["reproduced"] == r["replay"]["repeats"] == 3
    assert any("WARNING page leak" in line for line in evidence["diagnostics"])
    print(key, evidence["diagnostics"])
print("PASS R07: record page accounting; KHONG phai leak attribution day du")
PY
```

**Đạt phạm vi evidence:** record gốc có `outstanding=3`, record giảm có `outstanding=1`, replay đã lưu 3/3 và không có cùng warning trên đối chứng. Đó là số trang thiếu so baseline, không phải owner/stack của object bị leak.

**Không đạt phạm vi evidence:** không có warning dự kiến, không đủ replay hoặc warning cùng định danh xuất hiện ở đối chứng. Không có warning trong một workload sạch chỉ chứng minh chưa thấy lệch trang ở workload đó, không xác minh được khả năng phát hiện mọi leak. Live KB5 chưa chạy lại ở đây.

<a id="chay-r08"></a>
### 15.9. R08 — Accounting và kiểm tra đối chứng không cảnh báo sai

**Ubuntu terminal — QEMU mới, mask 0, thư mục đầu ra mới:**

```bash
python3 -m fuzzer.kernel_campaign run --kbug-mask 0 --iters 3 --length 8 --seed 26134 --jobs 1 --timeout 10 --expect 0 --out "$XV6_CHECK_DIR/control"
python3 - <<'PY'
import json, os
from pathlib import Path
s = json.loads((Path(os.environ["XV6_CHECK_DIR"]) / "control/summary.json").read_text())
print("statuses=", s["statuses"], "hang_candidates=", s["hang_candidates"])
assert s["origin"] == "qemu" and s["config"]["kbug_mask"] == 0
assert s["unique_defects"] == [] and s["planted_defects_found"] == []
assert s["statuses"] == {"completed": 3} and s["hang_candidates"] == 0
print("PASS R08: 3 scenario doi chung hoan tat, khong finding")
PY
```

**Đạt smoke này:** `statuses= {'completed': 3}`, `hang_candidates= 0`, `unique_defects: []`, `planted_defects_found: []` và `PASS R08`; kiểm thử budget/concurrency host tham chiếu các PASS ở R04.

**Không đạt smoke:** warning/panic bất thường hoặc không đủ 3 completed. Nếu timeout, bước smoke chưa đạt nhưng cần phân biệt chặn hợp lệ/hạ tầng, không tự gán false positive. Có thể `--expect 0` vẫn exit 0 khi không có finding nhưng có timeout, vì vậy đoạn Python kiểm tra completed riêng. Ba ca không chứng minh false-positive rate bằng 0; tập 150 ca lưu sẵn có 26 timeout, xem mục 14.

<a id="chay-r09"></a>
### 15.10. R09 — Demo tích hợp toàn hệ thống

**Ubuntu terminal — chạy mới, có build và QEMU thường, có fixture host riêng:**

```bash
python3 scripts/demo_reliability.py --run --output-dir "$XV6_CHECK_DIR/demo"
find "$XV6_CHECK_DIR/demo/reports" -name summary.json -print
```

**Đạt:** lệnh demo exit 0; thấy `fork test OK`, `ALL TESTS PASSED`, các dòng `[measured selected hooks]`, fixture ghi nhãn `[synthetic fixture, NOT a kernel vulnerability]`, cuối có `[summary] status=PASS output=...`. `...` là run path thực tế, không phải chuỗi phải khớp nguyên văn. Đọc summary ở đường dẫn `find` in ra; không dùng exit của `find` thay exit của demo.

**Không đạt:** `[summary] status=FAIL`, demo exit khác 0, lỗi stage, timeout, marker thiếu, disk hash thay đổi hoặc coverage không hoàn tất. Fixture EDU PASS không bù được pha normal/measured FAIL. Không dùng `--skip-measured` rồi tuyên bố đạt pha đo coverage. Các count cụ thể phụ thuộc build.

<a id="chay-r10"></a>
### 15.11. R10 — CSV có provenance và biểu đồ

**Ubuntu terminal — vẽ lại dữ liệu QEMU có sẵn, không chạy kernel lỗi:**

```bash
python3 scripts/plot_coverage.py --input artifacts/evaluation/seed26134/control/coverage.csv --output "$XV6_CHECK_DIR/control-coverage.png"
python3 - <<'PY'
import os
from pathlib import Path
p = Path(os.environ["XV6_CHECK_DIR"]) / "control-coverage.png"
assert p.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), "Output khong phai PNG"
print("PASS R10: plotter chap nhan CSV va tao PNG", p)
PY
```

**Đạt:** plotter exit 0 (CLI có thể không in gì), Python in `PASS R10` và ảnh mở được. Đường của CSV lưu sẵn kết thúc ở **65 selected-hook transitions**, không phải 65%. Có thể mở PNG bằng giao diện file của VS Code; không cần cài thêm lệnh mở ảnh để chạy kiểm tra.

**Không đạt:** parser CSV báo lỗi, provenance bị trộn, output thiếu hoặc PNG hỏng. Header PNG chỉ là smoke kiểm tra file, không độc lập chứng minh raw data đúng hay coverage đầy đủ. Nếu lần vẽ thất bại nhưng còn ảnh từ lần trước, không dùng ảnh cũ làm bằng chứng đạt lần mới.

<a id="chay-r11"></a>
### 15.12. R11 — Replay cùng testcase và giữ failure identity

**Ubuntu terminal — kiểm thử replay host rồi replay workload QEMU bình thường hai lần:**

```bash
python3 -m unittest discover -s tests -p 'test_fixture_minimization.py' -v
python3 - <<'PY'
from fuzzer.xv6_runner import Xv6Runner
ops = [{"name": "open", "args": ["README", 0]},
       {"name": "read", "args": [3, 16]},
       {"name": "close", "args": [3]}]
runner = Xv6Runner(build=False, timeout=30)
observed = []
for repeat in range(1, 3):
    r = runner(ops)
    assert r.status == "completed" and r.exit_code == 0 and r.guest_exit == 0
    assert r.returns == ((0, 3), (1, 16), (2, 0))
    observed.append(r.coverage)
    print("replay=", repeat, "status=", r.status, "returns=", r.returns)
assert observed[0] == observed[1], "Coverage khac nhau tren cung workload/build"
print("PASS R11: replay testcase thuong 2/2; KHONG tai hien loi kernel")
PY
```

**Đạt phạm vi chạy mới:** unittest `OK`, hai dòng `status= completed` với cùng returns và coverage, cuối `PASS R11`. Unit tests fixture kiểm tra replay thực sự chạy lại mock, giữ định danh và từ chối record bị sửa; không tạo ra lỗi kernel thật. Với replay kernel lỗi **đã lưu**, R05/R07 đọc evidence; record KB1–KB5 có gốc/giảm replay 3/3 và `absent_from_control=true`.

**Không đạt:** unittest FAIL, guest lỗi, thiếu một lần hoàn tất, returns/coverage khác nhau trên cùng build. Với failure replay, đổi sang diagnostic khác không được tính đạt. KB2 đối chứng timeout nhưng không có cùng panic ID nên record vẫn đánh dấu absent; không được diễn giải thành đối chứng completed. Tái hiện KB thật trong lần chạy hiện tại vẫn **NOT VERIFIED** vì không bật lỗi cố ý trong quy trình này.

<a id="demo"></a>
## 16. Hướng dẫn demo đồ án 5–10 phút

Chuẩn bị trước: môi trường mục 4, build mask 0, mở sẵn CSV/PNG và log có thật; chọn output-dir mới. Không cần bật lỗi hoặc chạy `evaluate` để trình bày bằng chứng lịch sử.

| Thời gian | Nội dung trình bày |
| --- | --- |
| 0–1 phút | Project 26134, phân công, sơ đồ mục 2; phân biệt host/guest và normal/fuzzkernel/bugkernel |
| 1–3 phút | `make qemu CPUS=3 PLANTED_BUG_MASK=0`; trong xv6 chạy `ls`, `echo hello`, `forktest`; chỉ ra `fork test OK`, thoát Ctrl-a rồi x |
| 3–5 phút | Chạy campaign mask 0 ngắn ở mục 6; đọc summary, số completed/timeout/finding và transitions; dùng open/read/close mục 8 nếu cần workload cố định |
| 5–6 phút | Mở biểu đồ đối chứng đã lưu; giải thích PC, transition duy nhất, buffer 256 và vì sao không có % toàn kernel |
| 6–8 phút | Chạy C harness host hoặc trình bày kết quả đã xác minh; mở log usertests/crash và bảng KB; nhấn mạnh KB là lỗi cài sẵn, EDU là tổng hợp |
| 8–10 phút | Giải thích reducer thật, replay identity, KB2 control timeout; nêu thiếu coverage-guided mutation, leak ownership và CI chưa xác minh |

Không chạy full usertests/evaluation mới trong thời lượng ngắn rồi giả định sẽ kịp. Demo tích hợp mục 11 có timeout normal 300 giây và còn pha build/plot; nên chuẩn bị trước. Không gọi một lần boot thành công là “đã kiểm thử toàn kernel”.

<a id="su-co"></a>
## 17. Khắc phục sự cố thường gặp

| Hiện tượng | Kiểm tra và xử lý |
| --- | --- |
| Không tìm thấy RISC-V GCC/binutils | Kiểm tra executable ở mục 4; Makefile ưu tiên unknown-elf trước linux-gnu. Có thể chọn `make TOOLPREFIX=riscv64-linux-gnu- kernel/kernel fs.img`; cần rebuild object khi đổi toolchain |
| apt không có gói QEMU | Đối chiếu bản Ubuntu; 24.04 workflow dùng `qemu-system-misc`, 26.04 dùng `qemu-system-riscv`. Kiểm tra executable thay vì đoán từ tên gói |
| QEMU quá cũ hoặc check version lỗi | Chạy `qemu-system-riscv64 --version`, `bc --version`, `make check-qemu-version`; yêu cầu ≥7.2; không hạ ngưỡng chỉ để bỏ lỗi |
| Python import/test/plot lỗi | Dùng Python ≥3.10, venv và requirements đúng mục 4; kiểm tra interpreter đang dùng. `pip check` lần này có lỗi pynacl/cffi, dù test vẫn chạy được |
| Biên dịch lỗi hoặc kết quả thay đổi sau đổi cờ | Đọc lỗi đầu tiên, phiên bản compiler, TOOLPREFIX và object cũ. Nếu cần clean, làm ở bản sao dùng riêng; không tự sửa mã để khớp README |
| xv6 báo không tìm thấy fuzzer/covdemo | Không có các lệnh đó. Fuzzer Python chạy trên Ubuntu; `fuzzexec` chỉ có trong image riêng của adapter, không nằm trong `UPROGS` của fs.img thường |
| Gõ `fuzzexec` nhưng guest exit lỗi | Cần fuzzkernel có control syscall và file scenario nhị phân hợp lệ. Không đưa JSON trực tiếp cho executor |
| Không thoát được QEMU | Ctrl-a, thả, x. Ctrl-c có thể đi vào guest; không phải cơ chế thoát đáng tin cậy |
| Cờ `SAN_W7_TEST`/`QEMU_EXTRA` không tác dụng | Không tồn tại trong build này; đọc bảng mục 7, không lấy biến từ tài liệu phiên bản khác |
| Đã đặt mask 0 nhưng nghi object còn lỗi | Chạy forced rebuild `planted_bugs.o` mask 0 rồi relink kernel thường như mục 6; Make không theo dõi thay đổi giá trị biến như dependency file |
| Fuzzer báo invalid arguments | Đừng dùng tham số `fuzzer_week7`; kiểm tra CLI riêng ở mục 8. Generic length cho phép 0, kernel_campaign length/iters/jobs phải >0 |
| Campaign không nhận output-dir | `--out` yêu cầu thư mục chưa tồn tại, tránh trộn/ghi đè kết quả; chọn tên mới |
| Timeout khi ghi pipe/read | Đọc operation cuối và console; pipe đầy mà không reader là chặn đúng ngữ nghĩa xv6, không tự nhận là bug |
| Không có log/JSON được README cũ nhắc | Kiểm tra cây artifact thật. Demo run trước có thể không được lưu; chạy lần mới ra output ngoài repo nếu cần, không tạo bằng chứng giả |
| Plotter từ chối input | Chỉ nhận CSV đúng schema, không phải raw log/JSON; metadata nguồn phải đồng nhất; không sửa số liệu để ép chạy |
| Coverage rỗng ở kernel thường | Bình thường: build này không export compiler hooks. Dùng fuzzkernel mask 0; không lấy `sepc` làm coverage |
| `make fmt`/CI format khác nhau | Bản pip pin là clang-format 21.1.8, hệ thống lần này là 14.0.0. Không chạy fmt trong tác vụ chỉ sửa README; CI apt không pin cùng bản nên cần đọc log cụ thể |
| GitHub Actions lỗi | Phân biệt lỗi cài gói, format, build, Python, timeout QEMU và pha isolated evaluation; kiểm tra artifact `fuzzer-evidence` nếu có. Chưa có bằng chứng CI hiện tại xanh, không coi workflow tồn tại là đã đạt |

<a id="han-che"></a>
## 18. Hạn chế và hướng phát triển

- Chưa coverage-guided mutation/corpus scheduling; số transitions mới hiện chỉ là thống kê. Bổ sung queue, seed selection và mutation cần kiểm thử độc lập.
- Coverage chỉ hai file, một worker/một hart; buffer giữ prefix giới hạn, PC phụ thuộc build/toolchain. Mở rộng instrumentation cần tránh recursion và thiết kế lại export/synchronization.
- Grammar theo mô hình FD giả định, chưa đủ ngữ nghĩa mọi syscall; filtering vẫn không loại hết chặn hợp lệ. Cần phân loại hang sâu hơn thay vì gán timeout thành defect.
- Poison phát hiện một lớp write-after-free; shadow/redzone chỉ có phạm vi hẹp. Chưa có sanitizer mọi load/store, object granularity tổng quát hoặc chứng minh không lỗi bộ nhớ.
- Leak detector là page accounting cô lập; chưa có identity, owner, stack attribution và xử lý nhiễu nhiều process. Scope tài nguyên tổng quát chưa được tích hợp mọi subsystem.
- Reducer không shrink đối số, không bảo đảm tối ưu toàn cục. Replay phụ thuộc môi trường và failure identity chuẩn hóa, không phải mọi diagnostic byte-identical.
- Năm KB là lỗi biết trước được cài riêng; năm EDU là mô phỏng. Chưa có bằng chứng tìm lỗ hổng mới, fuzz liên tục dài hạn, benchmark thống kê hoặc đầy đủ tỷ lệ coverage.
- R05–R06 còn tiêu chí nghiệm thu chưa xác nhận; thiếu đề R01–R11 gốc. Không đánh dấu “hoàn thành 100%”.
- Metadata artifact thiếu commit tự nhận diện; cần lưu provenance tái lập mạnh hơn trong công việc tiếp theo. Nhánh hiện tại có binary fuzzkernel được Git theo dõi; build ở workspace có thể làm dirty binary đó.
- **NOT VERIFIED trong đợt sửa tài liệu:** cài đặt apt/pip mới; full usertests/crash qua test-xv6; evaluation/replay kernel lỗi; GitHub Actions; toolchain macOS; formatter pin 21.1.8. Demo an toàn end-to-end đã được chạy bổ sung ở mục 15.1. Không chạy lỗi cố ý để hoàn tất tài liệu.

<a id="tham-khao"></a>
## 19. Tài liệu tham khảo và đóng góp

- MIT xv6-RISC-V: <https://github.com/mit-pdos/xv6-riscv>, tài liệu học phần <https://pdos.csail.mit.edu/6.1810/>; nguồn gốc giữ nguyên trong [README xv6](README).
- Giấy phép MIT và thông báo bản quyền MIT/Frans Kaashoek/Robert Morris/Russ Cox: [LICENSE](LICENSE). Khi phân phối phải giữ thông báo theo giấy phép.
- Phạm vi implementation và các mốc kiểm tra cũ: [fuzzer/README.md](fuzzer/README.md); demo có cả pha lỗi riêng nên đọc phân biệt: [scripts/DEMO.md](scripts/DEMO.md).
- Báo cáo và evidence: [completion_26134.md](artifacts/reports/completion_26134.md), [evaluation seed26134](artifacts/evaluation/seed26134/), [log completion](artifacts/logs/completion/).
- Mã nguồn và CI là cơ sở xác nhận tên lệnh: [Makefile](Makefile), [runner.mk](fuzzer/runner.mk), [workflow](.github/workflows/test.yml).

Đóng góp nên nêu branch/commit, phiên bản công cụ, mask, seed, số testcase, timeout và provenance; kèm log raw/summary thực tế nếu có, tách fixture tổng hợp khỏi QEMU. Đối chiếu với thành viên phụ trách module ở mục 1. Không đưa credential, venv/cache hay binary tạm vào thay đổi tài liệu. README này chỉ ghi lại hiện trạng `main@186c456`; không tự commit/push/merge hoặc sửa các tài liệu/mã nguồn khác.
