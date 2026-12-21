# Đợt UX — bổ sung tiện ích học tập quanh trợ giảng (22–28/12/2026)

Mục tiêu: sản phẩm dùng được hằng ngày, không chỉ là "danh sách + trình đọc + ô chat". Phạm vi nằm trong mục 3.2 của đề cương (học liệu, trợ giảng, bài tập, luyện tập, tiến độ, phản hồi của giảng viên). **Không đổi luồng truy xuất và sinh câu trả lời** của trợ giảng; ngoại lệ duy nhất là RV88 (ngưỡng cho đoạn mã), làm trước T24.

## Lịch

| Ngày | Task | Nội dung | Migration |
|---|---|---|---|
| 21/12 | [RV88](RV88.md) | Ngưỡng cổng cho đoạn mã, dòng "•" rỗng, nhãn loại tệp gốc, "nguồn N" trong gợi ý, link nguồn cùng tab | — |
| 22/12 | [UX1](UX1.md) | Khung ứng dụng (breadcrumb, Ctrl+K, chuông, chế độ tối, trang lỗi/rỗng), thông báo lớp, thông báo trong ứng dụng | 0011 |
| 23/12 | [UX2](UX2.md) | Trang chủ sinh viên, trang lớp có trạng thái từng mục | — |
| 23–24/12 | [UX3](UX3.md) | Trình đọc: nội dung chương, Trước/Tiếp, menu khi bôi đen, ghi chú và đánh dấu trang, tìm trong học liệu | 0012 |
| 24/12 | [UX4](UX4.md) | Tô màu mã và nút sao chép; trợ giảng có nút hỏi nhanh, thanh thao tác, phản hồi câu trả lời | 0013 |
| 25/12 | [UX5](UX5.md) | Hỏi giảng viên và hỏi đáp lớp | 0014 |
| 26/12 | [UX6](UX6.md) | Bài tập kèm tệp, trạng thái và đếm ngược, tự lưu nháp, bình luận | 0015 |
| 26/12 | [UX7](UX7.md) | Luyện tập theo phiên, ôn câu sai, báo câu hỏi lỗi | 0016 |
| 27/12 | [UX8](UX8.md) | Nhập danh sách CSV, bàn làm việc giảng viên, bảng điểm và xuất CSV | — |
| 27/12 | [UX9](UX9.md) | Hướng dẫn lần đầu, rà 360 px/bàn phím/axe, cập nhật E2E | — |
| 28/12 | T26 | Đóng băng chức năng, chạy lại E2E, quay lại video theo vai trò | — |

Số migration theo thứ tự merge. Task nào bị cắt thì task sau lấy số kế tiếp; không có hai nhánh cùng tạo migration một lúc.

## Thứ tự cắt khi trễ

Cắt từ trên xuống: UX9 phần hướng dẫn lần đầu → UX8 bàn làm việc (giữ bảng điểm và CSV) → UX7 ôn lặp lại theo ngày (giữ phiên luyện tập) → UX5 chế độ "cả lớp" (giữ hỏi riêng giảng viên) → UX6 bình luận → UX8 nhập CSV → UX6 tệp bài tập. **Không cắt:** RV88, UX1, UX2 phần trang lớp, UX3, UX4, UX5 phần hỏi riêng giảng viên.

## Nguyên tắc chung (mọi task UX)

1. Quyền kiểm ở máy chủ qua hàm trung tâm (`deps.py`, `auth/policy.py`). Không có quyền → 404; thiếu vai trò trên lớp đã biết → 403; admin không đọc nội dung học thuật. Mọi tìm kiếm trên nội dung học liệu đi qua `scoped_chunks` (I2).
2. Đối tượng gắn với học liệu (thông báo, ghi chú, câu hỏi, kết quả tìm) **kiểm lại quyền đọc lúc mở**: bản đã thu hồi, bị thay hoặc chuyển sang "chỉ giảng viên" thì không mở được, giao diện báo "Nguồn không còn khả dụng".
3. Mỗi bảng mới có test quyền đỏ trên mã cũ: người ngoài lớp, sinh viên lớp khác, admin, tài khoản bị khóa, lớp đóng.
4. Ghi của sinh viên khóa như RV38 (tài khoản, lớp, ghi danh `FOR SHARE`, giữ tới commit).
5. Hợp đồng `CONTRACT_V0.md` cập nhật trong cùng nhánh (bảng §3, API §5, phiên bản).
6. Không thêm hạ tầng: không email, không hàng đợi ngoài, không dịch vụ đám mây. Dependency mới phải nhỏ, giấy phép MIT/BSD/Apache, ghi lý do trong mô tả commit.
7. Văn bản giao diện tiếng Việt. Giữ hệ thiết kế hiện có (Be Vietnam Pro, Source Serif 4, JetBrains Mono, màu xanh DUT). Chế độ tối dùng cùng token màu.

## Nghiệm thu chung

- `./scripts/check.ps1` xanh (ruff, mypy strict, pytest, alembic check, eslint, tsc, vitest, build).
- Thử trên trình duyệt thật (skill `ui-check`): 1280 px và 360 px, chỉ bàn phím, trạng thái rỗng/lỗi/đang tải, không lỗi console.
- Nhánh chạm quyền hoặc truy xuất: subagent `permission-reviewer` trước khi merge.
- Ghi bằng chứng vào `docs/engineering/RUN_DEV.md` (lệnh, số test, ảnh/đường dẫn kiểm tra) và phần chưa kiểm.
