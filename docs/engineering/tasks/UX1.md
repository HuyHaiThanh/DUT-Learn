# UX1 — Khung ứng dụng, thông báo lớp và thông báo trong ứng dụng (22/12/2026)

- Nhánh `feat/UX1-shell-notifications` từ `main` sau RV88. Migration `0011_announcements_notifications`.
- Chung: xem [UX.md](UX.md).

## Phía máy chủ

### Bảng

| Bảng | Cột | Ràng buộc |
|---|---|---|
| announcements | class_id, title (≤ 200), body (Markdown ≤ 5.000), pinned bool, created_by | chỉ mục `(class_id, created_at)` |
| notifications | user_id, class_id, type, ref_type, ref_id, title (≤ 200), read_at NULL | không `updated_at`; chỉ mục `(user_id, read_at, created_at)` |

`type`: `material_published | assignment_published | grade_published | announcement | question_answered | question_new | practice_reported | submission_comment` (bốn loại sau dùng ở UX5–UX7).

### Tạo thông báo

- Ghi **trong cùng transaction** với sự kiện gốc: công bố học liệu (`visibility=students`) → mọi sinh viên của lớp; công bố bài tập → sinh viên; công bố điểm → sinh viên đó; thông báo lớp → sinh viên. Không tạo cho người gây ra sự kiện.
- Công bố lại bản mới của cùng học liệu: một thông báo mới ("Học liệu X đã cập nhật").
- "Sắp đến hạn" **không lưu**: tính khi đọc từ bài tập `published` có `due_at` trong 24 giờ tới mà sinh viên chưa nộp.

### API

| Method | Path | Vai trò | Ghi chú |
|---|---|---|---|
| GET | /me/notifications?limit=30&before= | user | mới nhất trước; mỗi mục `{id, type, class_id, title, created_at, read_at, target}`; kèm `unread_count` và các mục "sắp đến hạn" tính tại chỗ |
| POST | /me/notifications/read | user | `{ids: [...]}` hoặc `{all: true}`; chỉ đánh dấu của chính mình |
| GET | /classes/{id}/announcements | member | ghim trước, rồi mới nhất |
| POST | /classes/{id}/announcements | lecturer | |
| PATCH/DELETE | /announcements/{id} | lecturer của lớp | |

`target` được tính lại khi đọc: nếu người dùng không còn là thành viên lớp, lớp đóng (với sinh viên), hoặc đích không còn đọc được (học liệu thu hồi/ẩn, bài tập về nháp) thì `target=null` và giao diện hiện "Nội dung không còn khả dụng". Không trả nội dung học liệu trong thông báo, chỉ tiêu đề.

### Test quyền (đỏ trên mã cũ)

Sinh viên lớp khác không thấy thông báo lớp; sinh viên không đăng/sửa/xóa thông báo lớp (403); admin không phải thành viên → 404; đánh dấu đã đọc thông báo của người khác không có hiệu lực; học liệu "chỉ giảng viên" công bố không tạo thông báo cho sinh viên; học liệu bị thu hồi sau khi thông báo → `target=null`.

## Phía giao diện

1. **Thanh trên cùng** (`Shell`): logo · breadcrumb (`Lớp › Học liệu › Trang`) · ô "Tìm nhanh (Ctrl+K)" · chuông có số chưa đọc · nút chế độ sáng/tối · menu "?" · menu tài khoản. Ở 360 px: breadcrumb rút còn mục cuối, ô tìm thành biểu tượng.
2. **Tìm nhanh (Ctrl+K, "/")**: hộp lệnh tìm theo tên lớp, học liệu, bài tập, câu luyện tập trong các lớp của tôi (dữ liệu từ các API danh sách sẵn có, lọc phía client) và lệnh điều hướng ("Đi tới Tiến độ"). Tìm trong nội dung học liệu thêm ở UX3. Dùng thành phần Radix Dialog sẵn có; không thêm thư viện nếu không cần.
3. **Chuông**: danh sách thông báo, nhóm "Hôm nay / Trước đó", bấm thì đánh dấu đã đọc và đi tới đích; "Đánh dấu tất cả đã đọc". Làm mới khi focus lại cửa sổ và mỗi 60 giây (TanStack Query), không dùng WebSocket.
4. **Thông báo lớp**: khối ở đầu trang lớp (ghim trước, thu gọn khi dài); giảng viên có nút "Đăng thông báo" (Markdown, xem trước).
5. **Chế độ tối**: biến CSS cho mọi token màu; theo hệ điều hành lần đầu, lưu lựa chọn trong `localStorage`. Trình đọc PDF giữ nền trang sáng.
6. **Menu "?"**: phím tắt (Ctrl+K, "/", "?", phím ←/→ ở trình đọc), "Xem hướng dẫn" (UX9), thông tin phiên bản.
7. **Trang lỗi và trạng thái rỗng**: thành phần chung `EmptyState` (biểu tượng, câu giải thích, một hành động) và `ErrorPage` cho 404/403/lỗi máy chủ (nói điều gì xảy ra, việc có thể làm, mã yêu cầu `X-Request-ID` để báo lỗi). Thay các chỗ "Không có dữ liệu" hiện có.

## Test giao diện

Vitest: phím tắt mở hộp tìm; chuông hiện số chưa đọc và đánh dấu đã đọc; thông báo `target=null` hiện đúng câu; chế độ tối lưu lựa chọn. Playwright: luồng giảng viên đăng thông báo → sinh viên thấy chuông → bấm vào tới trang lớp.

## Phạm vi file

`app/notifications/` (mới: models, schemas, service, router), các nơi công bố trong `app/materials/publication.py`, `app/assignments/service.py`, `app/main.py`, migration 0011, `apps/web/src/App.tsx` (Shell), `apps/web/src/components/` (CommandPalette, NotificationBell, Breadcrumb, ThemeToggle, EmptyState, ErrorPage), `apps/web/src/features/announcements/`, CSS token, `CONTRACT_V0.md` (v0.47).
