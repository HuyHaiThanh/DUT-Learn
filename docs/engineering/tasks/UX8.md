# UX8 — Nhập danh sách CSV, bàn làm việc giảng viên, bảng điểm (27/12/2026)

- Nhánh `feat/UX8-lecturer-admin` từ `main` sau UX7. Không migration.
- Chung: xem [UX.md](UX.md). Chạm quyền → test quyền + `permission-reviewer`.

## 1. Nhập danh sách lớp (admin)

`POST /admin/classes/{id}/members/import?dry_run=true|false` (multipart CSV UTF-8, có hoặc không BOM, phân cách `,` hoặc `;`; ≤ 500 dòng, ≤ 1 MB). Cột: `email, full_name, student_code (tùy chọn), role (student|lecturer, mặc định student)`.
- `dry_run=true`: trả từng dòng `{row, email, action: create_user | enroll | already_member | error, message}`, không ghi gì.
- `dry_run=false`: một transaction; có dòng lỗi thì không ghi gì (409 kèm danh sách lỗi). Tài khoản mới nhận mật khẩu tạm ngẫu nhiên (12 ký tự); phản hồi trả **một lần** danh sách `{email, temp_password}`, không lưu dạng rõ, không ghi log. Ghi `audit_events`.
- Không đổi vai trò hệ thống, không kích hoạt lại tài khoản bị khóa (báo lỗi dòng đó).
- Giao diện: trang Thành viên lớp có "Nhập CSV" → tải tệp mẫu → xem trước có màu theo hành động → Xác nhận → tải `mat-khau-tam.csv` (cảnh báo chỉ hiện một lần).

Test: người không phải admin → 403; dòng trùng email trong tệp → lỗi dòng; email đã là thành viên → `already_member`; thất bại giữa chừng không để lại tài khoản; phản hồi không có `password_hash`.

## 2. Bảng điểm và xuất CSV (giảng viên)

- `GET /classes/{id}/gradebook`: hàng sinh viên × cột bài tập: điểm đã công bố, trạng thái (chưa nộp, đã nộp chưa chấm, nộp muộn), và tổng hợp luyện tập (đúng/đã làm). Không xếp hạng, không cột thứ hạng (T23).
- `GET /classes/{id}/gradebook.csv?include_drafts=false`: UTF-8 có BOM để mở bằng Excel; cột `ma_sv, ho_ten, email, <bài 1>, …`. `include_drafts=true` thêm cột "nháp" riêng, ghi rõ trong tên cột.
- Giao diện: lưới cố định cột tên, cuộn ngang; bấm ô mở bài nộp; nút "Xuất CSV".

Test: sinh viên → 403; giảng viên lớp khác → 404; CSV không chứa điểm nháp khi `include_drafts=false`.

## 3. Bàn làm việc giảng viên

Trang chủ giảng viên (`/giang-day`) và đầu trang lớp với vai giảng viên có khối **"Việc cần xử lý"** từ `GET /classes/{id}/workbench`:
- bài nộp chưa chấm (theo bài tập), câu hỏi chưa trả lời (UX5), câu AI chờ duyệt (`draft`), báo lỗi câu luyện tập chưa xử lý (UX7), học liệu xử lý lỗi hoặc đã sẵn sàng nhưng chưa công bố;
- tóm tắt tuần: số sinh viên hoạt động, số câu hỏi trợ giảng, % thiếu căn cứ, phản hồi "chưa đúng" (UX4, chỉ số tổng).

Mỗi dòng có nút đi thẳng tới chỗ xử lý. **Công cụ AI dạng thẻ**: "Đề xuất câu luyện tập từ học liệu" (luồng sẵn có), "Xem câu trợ giảng chưa trả lời được" — chỉ là tỷ lệ và số trang hay bị hỏi mà thiếu căn cứ, không có nội dung câu hỏi.

Test: sinh viên → 403; mọi số đếm chỉ của lớp đó.

## Phạm vi file

`app/admin/*`, `app/assignments/service.py`, `app/progress/*` hoặc `app/workbench/` (mới), `apps/web/src/pages/admin/Members.tsx`, `apps/web/src/pages/class/Gradebook.tsx` (mới), `apps/web/src/pages/Classes.tsx`, `CONTRACT_V0.md`.
