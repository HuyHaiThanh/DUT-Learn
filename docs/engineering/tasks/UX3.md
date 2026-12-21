# UX3 — Trình đọc chủ động: nội dung chương, menu khi bôi đen, ghi chú, tìm trong học liệu (23–24/12/2026)

- Nhánh `feat/UX3-reader` từ `main` sau UX2. Migration `0012_notes`.
- Chung: xem [UX.md](UX.md). Chạm truy xuất (tìm kiếm) → test quyền + `permission-reviewer`.

## 1. Tìm trong học liệu

`GET /classes/{id}/search?q=&material_id=&limit=20` (member).
- Chỉ lấy đoạn qua `scoped_chunks` (I2: bản đang hiệu lực, `published`, đúng lớp, người gọi là thành viên, sinh viên chỉ `visibility=students`). Không gọi LLM, không ghi `chat_messages`.
- So khớp từ khóa bằng PostgreSQL full-text cấu hình `simple` (giữ dấu tiếng Việt): `websearch_to_tsquery('simple', q)` trên `to_tsvector('simple', chunks.text)`. Không có kết quả thì thử lại bằng `ILIKE` từng từ (tên biến, tên hàm). `q` 2–200 ký tự.
- Kết quả: `{material_id, version_id, material_title, page_index, page_label, char_start, char_end, snippet}`; `snippet` cắt quanh từ khớp (≤ 240 ký tự), đánh dấu bằng vị trí, không trả HTML.
- Hiệu năng: chỉ mục GIN biểu thức trên `to_tsvector('simple', text)` (migration 0012); mục tiêu p95 < 300 ms trên corpus demo.

Test quyền (đỏ trên mã cũ vì endpoint chưa có, và đỏ nếu bỏ điều kiện): không trả đoạn của bản đã thu hồi, bản bị thay, học liệu "chỉ giảng viên" (với sinh viên), lớp khác, lớp đóng (với sinh viên); người ngoài lớp → 404; `material_id` của lớp khác → 404.

## 2. Ghi chú và đánh dấu trang

Bảng `notes`: user_id, class_id, material_id, version_id, page_index, char_start NULL, char_end NULL, quote (≤ 1.000) NULL, body (≤ 5.000) NULL, kind `note | bookmark`, source_message_id NULL (lưu từ câu trả lời trợ giảng, UX4).

| Method | Path | Ghi chú |
|---|---|---|
| GET | /me/notes?class_id=&material_id= | chỉ của tôi; mỗi mục kèm `available` (bản còn đọc được lúc này) |
| POST | /me/notes | kiểm tôi đọc được `version_id` ngay lúc tạo (cùng quy tắc trình đọc) |
| PATCH/DELETE | /me/notes/{id} | chỉ chủ sở hữu, khác → 404 |

Ghi chú gắn bản đã thu hồi hoặc bị thay vẫn giữ chữ của tôi nhưng `available=false`; không trả lại `quote` của bản đã thu hồi cho sinh viên (chỉ trả body). Giảng viên và admin không đọc được ghi chú của sinh viên.

Test quyền: người khác đọc/sửa/xóa ghi chú của tôi → 404; tạo ghi chú trên bản "chỉ giảng viên" bằng tài khoản sinh viên → 404; sau thu hồi, `available=false` và `quote` ẩn.

## 3. Giao diện trình đọc

1. **Ngăn "Nội dung chương"** (trái, thu được): học liệu cùng chương theo thứ tự, mục lục của học liệu đang đọc (RV58), dấu đã mở. Nút **Trước / Tiếp theo** ở cuối trang cuối và trên thanh công cụ (sang học liệu kế tiếp trong chương, rồi chương sau).
2. **Thanh tiến độ đọc** mảnh ở đầu (trang hiện tại / tổng).
3. **Menu nổi khi bôi đen** (chế độ Văn bản và lớp chữ PDF): "Hỏi trợ giảng" (điền sẵn "Giải thích đoạn: «…»" vào ô hỏi, giữ `material_id`/`page_index`), "Ghi chú", "Sao chép kèm nguồn" (chép đoạn + "— Tên học liệu, tr. N"). Bàn phím: Shift+mũi tên chọn rồi Ctrl+Shift+A mở menu.
4. **Khung phải có hai tab: Trợ giảng · Ghi chú.** Tab Ghi chú: ghi chú của học liệu này theo trang, bấm thì nhảy tới trang và tô đoạn; nút đánh dấu trang trên thanh công cụ.
5. **Tìm trong tài liệu**: ô tìm trên thanh công cụ (Ctrl+F khi focus trong trình đọc), danh sách kết quả theo trang, Enter/Shift+Enter sang kết quả kế/trước, tô sáng bằng cơ chế mở trích dẫn sẵn có. Hộp Ctrl+K (UX1) thêm mục "Tìm trong học liệu của lớp" gọi cùng API không có `material_id`.
6. **Trang "Ghi chú của tôi"** trong lớp (tab trong trang Tiến độ hoặc mục riêng): lọc theo học liệu, tìm theo chữ, nhãn "Nguồn không còn khả dụng".
7. 360 px: ngăn trái và khung phải thành ngăn kéo đáy; menu nổi thành thanh dưới cùng.

## Test giao diện

Vitest: menu bôi đen tạo đúng câu hỏi và ghi chú; Trước/Tiếp theo đúng thứ tự chương; tìm trong tài liệu nhảy trang. Playwright: tìm "đệ quy" trong lớp → mở đúng trang có tô sáng; ghi chú tồn tại sau tải lại.

## Phạm vi file

`app/search/` (mới) dùng `app/rag/scope.py`, `app/notes/` (mới), migration 0012, `app/main.py`, `apps/web/src/pages/Reader.tsx` (tách thành `features/reader/`), `apps/web/src/features/tutor/TutorPanel.tsx` (nhận câu hỏi điền sẵn), `CONTRACT_V0.md`.
