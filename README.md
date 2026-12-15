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
| R09 | Demo tích hợp | Có workflow demo thường và log PASS | [demo script](scripts/demo_reliability.py), [demo.log](artifacts/logs/completion/demo.log); chưa chạy lại toàn script lần này | Implemented but not fully verified |
| R10 | Số liệu và biểu đồ coverage | CSV có provenance, validator và PNG | [plotter](scripts/plot_coverage.py), [PNG](artifacts/evaluation/seed26134/control/coverage.png); vẽ lại thành công | Implemented and verified |
| R11 | Replay có kiểm tra | Replay host được chạy lại; QEMU KB có record 3/3 và đối chứng | [replay script](scripts/replay_bug.sh), [record KB3](artifacts/evaluation/seed26134/KB3/cases/KB3.json); không chạy lại kernel lỗi | Implemented but not fully verified |

Coverage-guided corpus selection/mutation: **Not implemented**. Không tự gán phần còn thiếu này cho một R-ID nếu chưa có đề gốc. Không quy đổi bảng thành tỷ lệ % hoàn thiện.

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
- **NOT VERIFIED trong đợt sửa tài liệu:** cài đặt apt/pip mới; toàn script demo end-to-end; full usertests/crash qua test-xv6; evaluation/replay kernel lỗi; GitHub Actions; toolchain macOS; formatter pin 21.1.8. Không chạy lỗi cố ý để hoàn tất tài liệu.

<a id="tham-khao"></a>
## 19. Tài liệu tham khảo và đóng góp

- MIT xv6-RISC-V: <https://github.com/mit-pdos/xv6-riscv>, tài liệu học phần <https://pdos.csail.mit.edu/6.1810/>; nguồn gốc giữ nguyên trong [README xv6](README).
- Giấy phép MIT và thông báo bản quyền MIT/Frans Kaashoek/Robert Morris/Russ Cox: [LICENSE](LICENSE). Khi phân phối phải giữ thông báo theo giấy phép.
- Phạm vi implementation và các mốc kiểm tra cũ: [fuzzer/README.md](fuzzer/README.md); demo có cả pha lỗi riêng nên đọc phân biệt: [scripts/DEMO.md](scripts/DEMO.md).
- Báo cáo và evidence: [completion_26134.md](artifacts/reports/completion_26134.md), [evaluation seed26134](artifacts/evaluation/seed26134/), [log completion](artifacts/logs/completion/).
- Mã nguồn và CI là cơ sở xác nhận tên lệnh: [Makefile](Makefile), [runner.mk](fuzzer/runner.mk), [workflow](.github/workflows/test.yml).

Đóng góp nên nêu branch/commit, phiên bản công cụ, mask, seed, số testcase, timeout và provenance; kèm log raw/summary thực tế nếu có, tách fixture tổng hợp khỏi QEMU. Đối chiếu với thành viên phụ trách module ở mục 1. Không đưa credential, venv/cache hay binary tạm vào thay đổi tài liệu. README này chỉ ghi lại hiện trạng `main@186c456`; không tự commit/push/merge hoặc sửa các tài liệu/mã nguồn khác.
