# UX5 — Hỏi giảng viên và hỏi đáp lớp (25/12/2026)

- Nhánh `feat/UX5-class-questions` từ `main` sau UX4. Migration `0014_class_questions`.
- Chung: xem [UX.md](UX.md). Chạm quyền → test quyền + `permission-reviewer`.

## Vấn đề

Trợ giảng nói "hãy hỏi giảng viên" nhưng không dẫn tới đâu. Sinh viên cần một chỗ hỏi người thật, gắn với đúng chỗ trong học liệu.

## Bảng

| Bảng | Cột |
|---|---|
| class_questions | class_id, author_id, title (≤ 200), body (Markdown ≤ 5.000), visibility `private | class`, anonymous bool (chỉ ẩn với sinh viên khác), material_id NULL, version_id NULL, page_index NULL, quote (≤ 1.000) NULL, tutor_snapshot JSONB NULL, status `open | answered | resolved`, pinned bool, hidden bool, answered_at NULL |
| class_question_replies | question_id, author_id, body (≤ 5.000), is_endorsed bool |
| class_question_votes | question_id, user_id (unique cặp) — "Tôi cũng thắc mắc" |

`tutor_snapshot`: khi sinh viên chọn "Đính kèm câu trả lời của trợ giảng", máy chủ **sao** nội dung tin `assistant` (phải là tin trong phiên của chính người gửi) và danh sách nguồn `{version_id, material_title, page_index, page_label}` vào đây. Không cấp quyền đọc lịch sử trợ giảng cho ai khác.

## Quyền

- `private`: tác giả và giảng viên của lớp. `class`: mọi thành viên lớp; khi `anonymous` thì sinh viên khác thấy "Một sinh viên", giảng viên luôn thấy tên. Admin không đọc được.
- Tạo: sinh viên lớp `open` đã ghi danh (khóa như RV38). Gắn `version_id` phải đọc được lúc tạo.
- Trả lời: giảng viên mọi câu; tác giả trên câu của mình (hỏi thêm). Sinh viên khác không trả lời (tránh phải kiểm duyệt).
- Giảng viên: đánh dấu đã giải quyết, ghim, ẩn (`hidden` → chỉ giảng viên và tác giả thấy), xác nhận câu trả lời, chuyển `private` → `class` chỉ khi tác giả đồng ý (không làm ở bản này; ghi giới hạn).
- Mở nguồn gắn kèm hoặc nguồn trong `tutor_snapshot`: đi qua trình đọc, kiểm quyền đọc của **người xem** lúc mở; không đọc được → "Nguồn không còn khả dụng".

## API

| Method | Path | Vai trò |
|---|---|---|
| GET | /classes/{id}/questions?filter=mine|open|answered|all&material_id= | member (lọc theo quyền ở trên) |
| POST | /classes/{id}/questions | student |
| GET | /questions/{id} | người có quyền xem |
| POST | /questions/{id}/replies | lecturer, tác giả |
| PATCH | /questions/{id} | tác giả (sửa khi chưa có trả lời), lecturer (status, pinned, hidden) |
| POST/DELETE | /questions/{id}/vote | member xem được, chỉ câu `class` |
| POST | /replies/{id}/endorse | lecturer |

Thông báo (UX1): câu mới → giảng viên của lớp (`question_new`); giảng viên trả lời → tác giả (`question_answered`).

## Test quyền (đỏ trên mã cũ)

Sinh viên khác đọc câu `private` → 404; sinh viên khác thấy tên tác giả câu `anonymous` → không; admin → 404; đính kèm tin trợ giảng của người khác → 404; sinh viên trả lời câu của người khác → 403; câu `hidden` không hiện với sinh viên khác; gắn học liệu "chỉ giảng viên" bằng tài khoản sinh viên → 404.

## Giao diện

1. Tab **Hỏi đáp** trong lớp: cột trái danh sách (ghim trước; nhãn Đã trả lời / Chưa trả lời / Đã giải quyết; nhãn "Riêng với giảng viên"; số "cũng thắc mắc"; lọc theo học liệu; ô tìm), cột phải chi tiết (nội dung, đoạn trích và nguồn bấm được, câu trả lời của trợ giảng đã đính kèm trong khung riêng, các trả lời có nhãn "Giảng viên" và "Đã xác nhận").
2. Từ trợ giảng (UX4) và từ menu bôi đen (UX3): "Hỏi giảng viên" mở hộp soạn điền sẵn tiêu đề, đoạn trích, trang, tùy chọn đính kèm câu trả lời AI; mặc định **Riêng với giảng viên**.
3. Giảng viên: bộ lọc "Chưa trả lời" mặc định, đếm trên tab, trả lời có thể chèn link trang học liệu.
4. 360 px: danh sách và chi tiết là hai màn, có nút quay lại.

## Phạm vi file

`app/questions/` (mới), migration 0014, `app/notifications/service.py`, `app/main.py`, `apps/web/src/pages/class/Questions.tsx` (mới), `apps/web/src/features/questions/`, `features/tutor/*`, `features/reader/*`, `CONTRACT_V0.md` (thêm hàng §3, API §5, quy tắc quyền §4).
