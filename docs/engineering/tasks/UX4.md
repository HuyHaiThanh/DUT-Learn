# UX4 — Hiển thị mã nguồn và trợ giảng dễ dùng hơn (24/12/2026)

- Nhánh `feat/UX4-code-tutor` từ `main` sau UX3. Migration `0013_answer_feedback`.
- Chung: xem [UX.md](UX.md). **Không đổi** prompt, truy xuất, cổng, kiểm lại nguồn (§5.1): mọi nút hỏi nhanh gửi câu hỏi thường qua `/tutor/ask`.

## 1. Hiển thị mã

- Tô màu cú pháp, số dòng, nút "Sao chép" ở: trình đọc chế độ Văn bản cho học liệu mã nguồn/notebook, khối mã trong câu trả lời trợ giảng, bài nộp và đề bài.
- Dùng `highlight.js` (BSD-3) chỉ nạp các ngôn ngữ có trong danh sách tải lên (C, C++, Java, Python, JS/TS, C#, SQL, Go, Kotlin, PHP); nạp lười theo ngôn ngữ để không phình bundle chính. Đoạn trích dẫn trong mã vẫn tô vùng `char_start..char_end` như hiện tại.
- Notebook: hiện ô Markdown và ô mã tách nhau (từ văn bản đã trích).

## 2. Trợ giảng

1. **Lời chào khi chưa hỏi gì**: tên trợ giảng, một câu "Mình chỉ trả lời từ học liệu của lớp và luôn dẫn nguồn", và **3 nút hỏi nhanh theo trang đang đọc**: "Giải thích trang này", "Cho một ví dụ", "Tóm tắt ý chính". Mỗi nút là câu hỏi mẫu có tên học liệu và số trang, gửi với `material_id`/`page_index` hiện tại.
2. **Thanh thao tác dưới mỗi câu trả lời**: Sao chép (kèm danh sách nguồn) · Lưu vào ghi chú (UX3, `source_message_id`) · Hữu ích / Chưa đúng · Hỏi giảng viên (UX5; trước UX5 thì ẩn).
3. **Câu "chưa đủ căn cứ"** có hai lối đi: "Tìm trong học liệu" (UX3, điền sẵn từ khóa của câu hỏi) và "Hỏi giảng viên".
4. **Xem trước nguồn**: di chuột hoặc focus vào số nguồn [n] hiện tên học liệu, trang và đoạn trích ngắn; bấm thì mở như hiện tại.
5. Dòng nhỏ dưới ô hỏi: "Trợ giảng có thể sai. Hãy đối chiếu nguồn." Chế độ Gợi ý có mô tả một dòng khác chế độ Trả lời.
6. Đang chờ: hiện các bước "Đang tìm trong học liệu… → Đang soạn câu trả lời" (theo thời gian, không cần streaming), nút Hủy giữ như hiện tại.

## 3. Phản hồi câu trả lời

Bảng `answer_feedback`: message_id (unique cùng user_id), user_id, rating `helpful | wrong`, reason `NULL | incorrect | not_in_source | unclear | other`, note (≤ 500) NULL.

| Method | Path | Vai trò | Ghi chú |
|---|---|---|---|
| PUT | /tutor/messages/{id}/feedback | chủ phiên hỏi | đặt hoặc đổi; chỉ tin `assistant` của phiên của tôi, khác → 404 |
| DELETE | /tutor/messages/{id}/feedback | chủ phiên hỏi | |
| GET | /classes/{id}/tutor-feedback | lecturer | chỉ số tổng: số câu hỏi, % thiếu căn cứ, số hữu ích/chưa đúng theo lý do, theo tuần. **Không** trả nội dung câu hỏi, câu trả lời, tên hay id người hỏi |

Giữ cam kết "lịch sử hỏi đáp chỉ người hỏi xem". Số liệu này dùng cho thử nghiệm người dùng (đề cương 3.3).

Test quyền: người khác đặt phản hồi cho tin của tôi → 404; sinh viên gọi `tutor-feedback` → 403; phản hồi của giảng viên trên lớp khác → 404; kết quả tổng không chứa chuỗi câu hỏi nào.

## Test giao diện

Vitest: nút hỏi nhanh gửi đúng câu và đúng `page_index`; tô màu không làm lệch vùng trích dẫn; phản hồi đổi trạng thái nút. Playwright: mở `Stack.cpp`, thấy tô màu và số dòng, bấm "Giải thích trang này".

## Phạm vi file

`apps/web/src/features/tutor/*`, `apps/web/src/components/CodeBlock.tsx` (mới), `apps/web/src/pages/Reader.tsx` hoặc `features/reader/`, `app/tutor/{models,schemas,router,service}.py` (chỉ phản hồi), migration 0013, `package.json` (`highlight.js`), `CONTRACT_V0.md`.
