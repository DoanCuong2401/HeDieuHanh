# Kernel Coverage Data Flow

## 1. Phạm vi

Sơ đồ mô tả thiết kế dự kiến cho prototype coverage.
Chưa phải chức năng đã triển khai.

Mỗi tiến trình được bật coverage có buffer riêng.
Executor đọc coverage của con trực tiếp khi con là ZOMBIE,
trước khi gọi wait để thu hồi con.

## 2. Luồng thu thập và trả dữ liệu

```mermaid
flowchart TD
    A["Executor cha"] -->|"fork và lưu PID"| B["Tiến trình con"]
    B -->|"cov_ctl ENABLE"| C["Cấp buffer và bật thu thập"]
    C --> D["Thực hiện chuỗi syscall"]
    D --> E["Các điểm được gắn trong kernel"]
    E -->|"Ghi mã điểm"| F["Buffer riêng của con"]
    D -->|"exit"| G["Ngừng ghi và chuyển ZOMBIE"]
    F --> H["Snapshot coverage trong kernel"]
    G --> H
    A -->|"cov_read theo PID"| H
    H -->|"Thả khóa rồi copyout"| I["Vùng nhận của cha"]
    I --> J["Lưu log và tìm điểm mới"]
    J --> K["wait thu hồi con"]
    K --> L["freeproc giải phóng buffer"]
```

## 3. Luồng điều khiển của executor

```mermaid
flowchart TD
    A["Tạo con và đặt giới hạn thời gian"] --> B["Gọi cov_read"]
    B --> C{"Kết quả"}
    C -->|"Thành công"| D["Kiểm tra header và lưu coverage"]
    C -->|"-2 Chưa sẵn sàng"| E{"Hết thời gian"}
    E -->|"Chưa"| F["Chờ ngắn"]
    F --> B
    E -->|"Rồi"| G["Xử lý timeout và yêu cầu dừng con"]
    C -->|"Lỗi khác"| H["Ghi lỗi thu thập"]
    D --> I["Thu hồi con bằng wait"]
    G --> I
    H --> I
```

## 4. Dữ liệu giữa các thành phần

| Nguồn | Đích | Dữ liệu |
|---|---|---|
| Executor | Tiến trình con | Testcase, seed và cấu hình chạy |
| Tiến trình con | API điều khiển | RESET, ENABLE hoặc DISABLE |
| Điểm trong kernel | Buffer coverage | Mã điểm thực thi |
| Executor | API đọc | PID con, địa chỉ và kích thước vùng nhận |
| API đọc | User space của executor | version, count, capacity, overflow và mã điểm |
| Executor | Log hoặc corpus | Testcase ID, seed, coverage và trạng thái chạy |

## 5. Quy tắc xử lý

- Executor không gọi wait trước khi đọc xong hoặc quyết định
  bỏ kết quả coverage.
- Không gọi copyout khi giữ spinlock.
- Nếu buffer đầy, dừng ghi thêm và đặt overflow.
- Nếu API đọc trả lỗi, không sử dụng dữ liệu nhận được.
- Nếu con chưa có buffer, ghi nhận thiếu dữ liệu; không coi
  đây là testcase có coverage rỗng hợp lệ.
- Với lỗi thu thập khi con còn chạy, executor phải bảo đảm
  con kết thúc hoặc yêu cầu dừng trước khi thu hồi.
- Khi timeout, phải có giới hạn chờ và cơ chế giám sát;
  kill không bảo đảm xử lý được một kernel đã treo.
- Khi kernel panic hoặc treo, bộ giám sát ngoài QEMU lưu
  testcase và log; không bảo đảm lấy được coverage.
- Coverage của tiến trình cháu chưa được tổng hợp.

## 6. Nội dung cần nhóm xác nhận

- Executor hỗ trợ trình tự đọc coverage trước wait.
- API và định dạng dữ liệu khớp coverage-design.md.
- Một con testcase được thực thi tại một thời điểm cho mỗi executor.
- Thống nhất timeout, kill, thu hồi tiến trình và reset QEMU.
- Thống nhất commit kernel và phiên bản bảng mã điểm.


## 7. Full-session coverage verification (R07)

Verification date: 2026-12-14.

Runtime configuration:

- Fuzzer: fuzzer_week7
- Seed: 12345
- Testcases per session: 100
- QEMU configurations: CPUS=1 and CPUS=4
- Coverage source: real kernel coverage API

### Experimental results

| Metric | CPU1 | CPU4 |
|---|---:|---:|
| Requested testcases | 100 | 100 |
| Validated testcases | 100 | 100 |
| Validation PASS | 100 | 100 |
| Validation FAIL | 0 | 0 |
| Coverage errors | 0 | 0 |
| Total coverage records | 948 | 948 |
| Cumulative unique points | 13 | 13 |
| Corpus entries | 4 | 4 |
| Corpus replay | PASS | PASS |
| CSV validation | PASS | PASS |

The generated CPU1 and CPU4 coverage CSV files are
byte-for-byte identical.

### Coverage growth

| Testcase | New unique points | Cumulative unique |
|---:|---:|---:|
| 0 | 0 | 0 |
| 1 | 8 | 8 |
| 2 | 2 | 10 |
| 3 | 1 | 11 |
| 4 | 2 | 13 |
| 5-100 | 0 | 13 |

### Evidence files

- results/final-experiment/baseline-cpu1.log
- results/final-experiment/baseline-cpu4.log
- results/final-experiment/coverage-cpu1.csv
- results/final-experiment/coverage-cpu4.csv
- results/final-experiment/coverage-cpu1.png
- results/final-experiment/coverage-cpu4.png

### Reproduction

    python3 tools/coverage_session.py input.log output.csv
    python3 tools/check_coverage_csv.py output.csv
    python3 tools/plot_coverage.py output.csv output.png

Plotting environment:

- NumPy 1.26.4
- Matplotlib 3.8.4

### Limitations

Coverage counters are obtained from the real kernel coverage API.
The session parser validates reported counters but does not
independently reconstruct individual coverage point IDs.

Coverage reaches a plateau after testcase 4.
The 13 unique points represent observed instrumented kernel
points, not complete kernel code coverage.

Full descendant-process coverage aggregation remains outside
the verified scope of this experiment.

R07 status: VERIFIED for the current fuzzer implementation.
