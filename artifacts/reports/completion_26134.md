# Báo cáo hoàn thiện dự án 26134

Ngày 15/12/2026. Nền: commit `6bd625d`.
Môi trường: Ubuntu, QEMU 10.2.1, riscv64-unknown-elf-gcc 14.2.0, Python 3.14.4.

## Kết quả chính

Fuzzer phát hiện đủ 5 lỗi được cài sẵn trong các đường syscall thật của xv6. Mỗi lỗi
có input tối giản, tái lập 3/3 lần trong QEMU và không xuất hiện trên kernel đối chứng.

| Lỗi | Loại | Phát hiện ở ca | Số thao tác trước và sau tối giản | Chẩn đoán |
| --- | --- | --- | --- | --- |
| KB1 | Use-after-free | 79 | 22 → 4 | `kcov_san: page integrity failure` |
| KB2 | Tràn bộ đệm heap | 3 | 19 → 3 | `ksan: heap buffer overflow` |
| KB3 | Double free | 1 | 21 → 3 | `ksan: double free` |
| KB4 | Tràn số nguyên | 111 | 19 → 3 | `log_write outside of trans` |
| KB5 | Rò rỉ trang nhớ | 4 | 20 → 1 | `WARNING page leak` |

Cấu hình: seed 26134, 150 ca, 24 thao tác mỗi ca. Dữ liệu nằm trong
[artifacts/evaluation/seed26134](../evaluation/seed26134/).

Đây là lỗi do nhóm cài vào kernel riêng `kernel/bugkernel-<mask>`, mặc định không build.
Nhóm không tuyên bố tìm ra lỗ hổng mới của xv6. EDU001–EDU005 vẫn là mô phỏng trên host
và không được tính vào kết quả này.

## Checklist trước khi nộp

- [x] R01–R04: build và kiểm thử hồi quy có log ([usertests](../logs/completion/usertests.log), [crash](../logs/completion/crash.log)).
- [ ] R05–R06: đủ 5 lỗi kernel và 5 reproducer. **Còn chờ giảng viên xác nhận tiêu chí.**
- [x] R07–R08: leak detector tìm ra KB5, không cảnh báo sai trong 150 ca đối chứng. Giới hạn: [fuzzer/README.md](../../fuzzer/README.md).
- [x] R09: demo live theo [DEMO.md](../../scripts/DEMO.md).
- [x] R10: [CSV](../evaluation/seed26134/control/coverage.csv) và [PNG](../evaluation/seed26134/control/coverage.png) từ 150 ca QEMU thật.
- [x] R11: replay 3/3 cho cả 5 lỗi, có kiểm tra trên kernel đối chứng.
- [ ] CI: đã viết thêm job `fuzzer`, **chưa chạy trên GitHub**.
- [x] README và DEMO.md đã cập nhật.
- [x] Báo cáo tách riêng fixture, kernel thật và mục chưa đạt.

## Điểm cần nói rõ khi bảo vệ

- Kết quả phụ thuộc seed. Với 150 ca, seed 1 cũng tìm đủ 5 lỗi, còn seed 2 chỉ tìm được 4
  (thiếu KB4).
- Coverage dừng ở 65 chuyển tiếp từ ca thứ 10, vì chỉ `sysproc.c` và `sysfile.c` được gắn hook.
  Đây không phải tỷ lệ phủ toàn kernel.
- Fuzzer sinh ngẫu nhiên theo grammar, chưa dùng coverage để dẫn hướng.
- 26 trên 150 ca đối chứng bị timeout, đều do ghi quá 512 byte vào pipe không có tiến trình đọc.
  Đây là hành vi đúng của xv6.
- `kill(1)` làm xv6 gốc panic với `init exiting`, nên chiến dịch bỏ qua lời gọi này.

## Câu hỏi cần giảng viên xác nhận (R05)

Năm lỗi cài sẵn trong kernel riêng, được fuzzer phát hiện qua syscall thông thường, có đáp ứng
yêu cầu "planted bugs" của đề bài không?
