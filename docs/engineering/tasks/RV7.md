# RV7 — Sửa lỗi giao diện sau rà soát truy cập và trải nghiệm

Nguồn: Codex rà soát chỉ đọc `apps/web/src` ngày 17/12/2026. Tech Lead phân loại:

| Mục | Mức | Quyết định |
| --- | --- | --- |
| A. 429 `auth_busy` (RV6) bị hiểu là khóa đăng nhập 15 phút | P2 (lỗi do RV6) | Sửa |
| B. Lỗi tải trang tài liệu unmount trợ giảng, mất câu hỏi đang soạn | P2 | Sửa |
| C. Đóng dialog AI đề xuất bằng Esc làm mất thông báo lỗi/0 câu | P3 | Sửa |
| D. Không chuyển focus sau điều hướng SPA | P3 | Không sửa trong đồ án; ghi giới hạn |
| E. Bộ đếm "Đã chờ … giây" nằm trong live region, cập nhật mỗi giây | P3 | Sửa |
| F. Lỗi đổi mật khẩu chưa nối `aria-describedby`, không focus trường sai | P3 | Sửa |
| G. Luyện tập: lỗi `source_changed` khi duyệt/công bố không làm mới danh sách | P3 | Sửa |
| H. Phương án luyện tập có khối mã dài tràn ngang ở 360 px | P3 | Sửa |

## A. Đăng nhập khi hệ thống bận

- `apps/web/src/pages/Login.tsx`: phân biệt theo `error.code`. `too_many_attempts` (hoặc mã khóa hiện có) giữ hành vi khóa theo `details.retry_after_seconds`. `auth_busy`: hiện "Hệ thống đang bận, vui lòng thử lại sau ít phút." (thông báo từ máy chủ), chỉ khóa nút trong số giây của header `Retry-After` nếu `ApiError` có truy cập được header; nếu không có thì khóa tối đa 5 giây. Không bao giờ dùng mặc định 900 giây cho `auth_busy`.
- Nếu `ApiError` chưa giữ `Retry-After`, thêm vào `apps/web/src/api/client.ts` (trường tùy chọn, không phá kiểu hiện có).
- Vitest: 429 `auth_busy` → thông báo bận, nút bấm lại được sau ≤ 5 s (fake timers); 429 khóa cũ → giữ nguyên test hiện có.

## B. Giữ trợ giảng khi trang tài liệu lỗi

- `apps/web/src/pages/Reader.tsx`: lỗi tải **trang** (không phải lỗi quyền 403/404/410 của chính học liệu) chỉ hiển thị trong pane tài liệu kèm nút "Thử lại"; `TutorPanel` vẫn mounted, câu hỏi đang gõ và lịch sử giữ nguyên. Lỗi quyền/thu hồi giữ hành vi hiện tại.
- Vitest: gõ câu hỏi, đổi trang, request trang lỗi 500 → câu hỏi còn trong ô; bấm "Thử lại" tải lại trang. Phải thất bại trên mã cũ.

## C. Kết quả AI đề xuất không mất khi đóng dialog

- `apps/web/src/features/practice/GenerateDialog.tsx`: trạng thái đang tạo, lỗi và "không tạo được câu nào" hiển thị ở trang luyện tập ngoài dialog (vùng `role="status"`/`alert` hiện có của trang nếu có), kèm nút mở lại dialog. Mở lại không xóa thông báo cho tới khi người dùng gửi yêu cầu mới.
- Vitest: Esc khi đang chờ → request lỗi → thông báo lỗi hiện trên trang.

## E. Live region của trợ giảng

- `apps/web/src/features/tutor/TutorPanel.tsx`: bộ đếm giây ra ngoài vùng `aria-live`; live region chỉ thông báo lúc bắt đầu chờ và lúc có kết quả/lỗi (giữ nguyên các thông báo hiện có như "Trợ giảng đã trả lời.").
- Vitest: trong khi chờ, nội dung live region không đổi theo thời gian (fake timers).

## F. Đổi mật khẩu

- `apps/web/src/features/PasswordDialog.tsx`: mỗi lỗi trường có `id`, input nối `aria-describedby`; sau validation thất bại focus vào trường sai đầu tiên. `invalid_current_password` hiện dưới trường "Mật khẩu hiện tại" (cùng cách nối).
- Vitest cho cả ba ca (ngắn, không khớp, sai mật khẩu hiện tại).

## G. Luyện tập khi nguồn đổi

- `apps/web/src/features/practice/Practice.tsx`: mutation duyệt/công bố/chuyển trạng thái nhận lỗi `source_changed` hoặc `invalid_transition` → invalidate danh sách câu hỏi của lớp để cảnh báo nguồn hiện ra.
- Vitest: mutation trả 409 `source_changed` → danh sách được tải lại và cảnh báo nguồn cũ hiện.

## H. Tràn ngang 360 px

- `apps/web/src/features/practice/practice.css` (và component): phần nội dung phương án `min-width: 0; flex: 1`; `<pre>` bên trong cuộn ngang trong khung.
- Tech Lead kiểm trình duyệt 360 px.

## Ràng buộc chung

- Không đổi API/máy chủ trừ khi mục A cần đọc header phía client. Văn bản giao diện tiếng Việt; mã tiếng Anh.
- Chạy `npm run lint`, `npm run typecheck`, Vitest nếu sandbox cho phép; ghi rõ test nào đã chứng minh thất bại trên mã cũ và phần chưa chạy.
