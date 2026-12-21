# UX2 — Trang chủ sinh viên và trang lớp (23/12/2026)

- Nhánh `feat/UX2-home-class` từ `main` sau UX1. Không migration.
- Chung: xem [UX.md](UX.md).

## Vấn đề

Sinh viên mở web không biết hôm nay cần làm gì; trang lớp là một danh sách tên tệp, không biết mục nào đã đọc, mục nào mới, mỗi mục là loại gì và dài bao lâu.

## Phía máy chủ

### `GET /me/dashboard` (user)

Theo từng lớp `open` mà tôi là sinh viên:
- `class` (mã học phần, tên, mã lớp, học kỳ, tên giảng viên);
- `materials_opened` / `materials_total` (đúng định nghĩa `progress/me`, T23);
- `new_count`: học liệu và bài tập công bố trong 7 ngày mà tôi chưa mở;
- `due`: bài tập `published` có `due_at` trong 7 ngày tới, kèm trạng thái của tôi `not_submitted | submitted | late | graded`;
- `announcements`: 3 thông báo lớp mới nhất (tiêu đề, ngày, ghim).

Thêm `continue` (từ `/me/continue`) và `review_due` (số câu luyện tập cần ôn hôm nay, trả 0 đến khi có UX7). Giảng viên gọi thì chỉ nhận các lớp mình là sinh viên (thường rỗng); trang chủ giảng viên giữ danh sách lớp và thêm số việc chờ (UX8).

### Mở rộng danh sách sẵn có

- `GET /classes/{id}/materials`: thêm `published_at` của bản đang công bố và, với sinh viên, `opened` (đã có sự kiện `material_opened` cho học liệu này) và `last_page` (từ `reading_positions`, chỉ khi còn hiệu lực).
- `GET /classes/{id}/assignments`: với sinh viên thêm `my_status` như trên.
- `GET /classes/{id}`: thêm `lecturers: [{full_name}]` (chỉ tên, không email) và các con số tổng (học liệu, bài tập, câu luyện tập đã công bố).

### Test quyền

`/me/dashboard` không lộ lớp đã đóng, lớp đã bị xóa ghi danh, học liệu "chỉ giảng viên"; `opened`/`last_page` là của chính người gọi; sinh viên lớp khác không đọc được `lecturers` của lớp này (404).

## Phía giao diện

1. **Trang chủ sinh viên** (`/hoc`):
   - Lời chào và một dòng "Hôm nay: 2 bài sắp đến hạn, 3 học liệu mới".
   - Thẻ "Tiếp tục đọc" (tên học liệu, trang, nút Mở).
   - **Dòng thời gian 7 ngày**: bài tập theo ngày đến hạn, nhãn trạng thái, nút "Nộp bài" hoặc "Xem nhận xét".
   - **Thẻ lớp**: dải màu cố định theo mã lớp, mã và tên học phần, giảng viên, thanh tiến độ "đã mở 5/9 học liệu", chấm "3 mới".
   - Khối "Thông báo mới" và "Cần ôn hôm nay" (ẩn khi 0).
   - Trạng thái rỗng khi chưa được ghi danh lớp nào.
2. **Trang lớp** (`/lop/:id`):
   - **Banner lớp**: mã học phần, tên, lớp, học kỳ, giảng viên, các con số tổng; các tab Học liệu · Bài tập · Luyện tập · Hỏi đáp (UX5) · Tiến độ.
   - Thông báo lớp (UX1) dưới banner.
   - **Chương** thu/mở được, "Mở rộng tất cả / Thu gọn tất cả", nhớ trạng thái trong phiên; dòng "3/5 mục đã mở" ở mỗi chương.
   - **Mỗi mục**: biểu tượng theo `source_format` (RV88), tiêu đề, "Slide · 44 trang · khoảng 45 phút" (ước tính 1 phút/trang slide, 2 phút/trang tài liệu, theo số dòng cho mã), dấu đã mở hoặc "Đọc tiếp trang 12", chấm "Mới" (công bố ≤ 7 ngày, chưa mở).
   - Giảng viên thấy thêm trạng thái xử lý (đang xử lý, lỗi, chưa công bố) và thao tác nhanh.
3. 360 px: thẻ lớp một cột, dòng thời gian dạng danh sách.

## Test giao diện

Vitest: ước tính thời gian; nhãn trạng thái bài tập; chương thu/mở. Playwright: sinh viên vào `/hoc` thấy bài sắp đến hạn và bấm tới bài tập; mở học liệu rồi quay lại thấy dấu đã mở.

## Phạm vi file

`app/progress/` (hoặc `app/dashboard/` mới), `app/materials/{schemas,service}.py`, `app/assignments/{schemas,service}.py`, `app/courses/{schemas,service}.py`, `apps/web/src/pages/{Classes,ClassPage}.tsx`, `apps/web/src/pages/class/ClassLayout.tsx`, `apps/web/src/features/materials.tsx`, `CONTRACT_V0.md`.
