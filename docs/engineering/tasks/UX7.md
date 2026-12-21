# UX7 — Luyện tập theo phiên, ôn câu sai, báo câu hỏi lỗi (26/12/2026)

- Nhánh `feat/UX7-practice-sessions` từ `main` sau UX6. Migration `0016_practice_reports`.
- Chung: xem [UX.md](UX.md). Giữ I5 (không lộ `answer_key`/`explanation` trước khi nộp) và I7.

## Vấn đề

Luyện tập là một danh sách dài; không luyện theo chương, không biết câu nào đã sai, không có nhịp "làm một phiên rồi xem kết quả".

## Phía máy chủ

- `GET /classes/{id}/practice` (sinh viên) thêm cho mỗi câu: `lesson_id`, `my_last` `{is_correct, submitted_at} | null`, `review_due_at | null`.
- Lịch ôn (tính khi đọc từ `practice_attempts`, không bảng mới): lần gần nhất sai → ôn sau 1 ngày; đúng sau khi từng sai: lần đúng liên tiếp thứ 1 → 3 ngày, thứ 2 → 7 ngày, thứ 3 → hết ôn. Câu chưa từng sai không vào lịch. Hàm thuần, có test.
- `GET /classes/{id}/practice/review` (student): các câu `review_due_at <= now`, tối đa 10.
- Báo câu hỏi lỗi: bảng `practice_reports` (question_id, student_id, reason `wrong_key | unclear | off_topic | other`, note ≤ 500, resolved_at NULL); `POST /practice/{id}/reports` (sinh viên đã làm câu này; mỗi sinh viên một báo cáo mở mỗi câu), `GET /classes/{id}/practice/reports` và `POST /practice-reports/{id}/resolve` (lecturer). Báo cáo → thông báo `practice_reported` cho giảng viên.
- `review_due` trong `/me/dashboard` (UX2) lấy từ đây.

Test quyền: sinh viên báo câu chưa làm → 409; sinh viên đọc danh sách báo cáo → 403; báo cáo câu lớp khác → 404; `my_last` không bao giờ là của người khác; danh sách ôn không có `answer_key`.

## Giao diện

1. **Trang Luyện tập**: chọn chương (hoặc "Tất cả"), bộ lọc Chưa làm / Làm sai lần gần nhất / Cần ôn hôm nay; nút **"Bắt đầu phiên (5 câu)"** và **"Ôn câu sai (N)"**.
2. **Phiên luyện tập**: một câu mỗi màn; chấm tiến độ 1–5 ở trên (xanh đúng, đỏ sai, xám chưa làm); nút Kiểm tra (gửi lượt như hiện tại, có key chống trùng) và Bỏ qua; sau kiểm tra hiện đúng/sai, giải thích, "Xem lại trong học liệu" (cùng tab, RV88 C5), "Báo câu hỏi lỗi"; phím Enter = Kiểm tra/Tiếp, 1–4 chọn phương án.
3. **Màn kết quả**: 4/5 đúng, danh sách câu sai kèm nguồn, nút "Ôn lại các câu sai" và "Phiên mới".
4. Giảng viên: tab "Báo lỗi" trong quản lý câu luyện tập, đánh dấu đã xử lý; sửa câu dùng luồng `supersedes_id` sẵn có.
5. Phiên giữ trong `sessionStorage` (như RV29) để chuyển trang không mất.

## Phạm vi file

`app/practice/*`, migration 0016, `app/notifications/service.py`, `apps/web/src/features/practice/*`, `apps/web/src/pages/class/Practice.tsx`, `CONTRACT_V0.md` (§5.2).
