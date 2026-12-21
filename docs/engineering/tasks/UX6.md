# UX6 — Bài tập kèm tệp, trạng thái, tự lưu nháp, bình luận (26/12/2026)

- Nhánh `feat/UX6-assignment-files` từ `main` sau UX5. Migration `0015_assignment_files_comments`.
- Chung: xem [UX.md](UX.md). Chạm quyền và lưu tệp → test quyền + `permission-reviewer`.

## Vấn đề

Sinh viên CNTT nộp bài lập trình nhưng bài nộp chỉ là ô văn bản; giảng viên không đính kèm được tệp đề.

## Tệp

Bảng `assignment_files` (assignment_id, storage_key, filename, size_bytes, checksum_sha256, content_type) và `submission_files` (submission_version_id, cùng các cột). Lưu như học liệu (`app/materials/storage.py`), không trong `chunks`, **không** vào truy xuất của trợ giảng.

- Giới hạn: tối đa 5 tệp mỗi lần nộp và mỗi đề, ≤ 10 MB mỗi tệp, đuôi `c h cpp cc hpp java py js ts cs sql go kt php ipynb txt md pdf zip`. Kiểm đuôi và kích thước ở máy chủ; tên tệp làm sạch (bỏ đường dẫn, ký tự điều khiển). Zip **không** giải nén ở máy chủ.
- `POST /assignments/{id}/submissions` nhận multipart: `content` (0–20.000 ký tự) + `files[]` + `idempotency_key`; phải có ít nhất nội dung hoặc một tệp. `payload_hash` gồm nội dung và SHA-256 của từng tệp theo thứ tự (I7). Tệp ghi trước, bản ghi sau, cùng transaction với bản nộp; lỗi thì xóa tệp đã ghi.
- Tải: `GET /assignment-files/{id}` (member đọc được bài tập), `GET /submission-files/{id}` (sinh viên chủ bài, giảng viên lớp), `GET /submission-versions/{id}/archive` (giảng viên: zip mọi tệp + `noi-dung.md`). Luôn `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`; không phục vụ inline (kể cả PDF) để tránh chạy nội dung do sinh viên tải lên.
- Giảng viên thêm/xóa tệp đề khi bài tập `draft` hoặc `published`.

## Bình luận

Bảng `submission_comments` (submission_id, author_id, body ≤ 2.000). Chỉ sinh viên chủ bài và giảng viên của lớp đọc/ghi. Giảng viên bình luận → thông báo cho sinh viên; sinh viên bình luận → thông báo cho giảng viên (`type` mới `submission_comment`).

## Test quyền (đỏ trên mã cũ)

Sinh viên khác tải tệp nộp → 404; sinh viên tải tệp đề của bài `draft` → 404; đuôi `.exe`, tệp 11 MB, 6 tệp → 422 kèm mã lỗi riêng; gửi lại cùng key và cùng tệp → kết quả cũ, khác tệp → 409; bài `closed` → 409; sinh viên đọc bình luận bài người khác → 404; admin → 404.

## Giao diện

1. **Danh sách bài tập** dạng bảng: tên, hạn (kèm "còn 2 ngày 3 giờ", đỏ khi < 24 giờ), trạng thái của tôi (Chưa nộp · Đã nộp · Nộp muộn · Đã chấm 9/10), số tệp đề.
2. **Trang bài tập của sinh viên**: đề (Markdown, khối mã tô màu UX4), tệp đề; khung nộp có ô văn bản + vùng kéo-thả tệp (danh sách tệp, kích thước, xóa trước khi nộp, báo lỗi từng tệp); **tự lưu nháp** nội dung vào `localStorage` mỗi 2 giây ("Đã lưu nháp lúc 14:32"), khôi phục khi quay lại; lịch sử các lần nộp; điểm, nhận xét; luồng bình luận.
3. **Trang chấm của giảng viên**: danh sách bài nộp có lọc trạng thái, tệp tải được, nút "Tải cả bài", ô bình luận cạnh ô nhận xét chấm.
4. 360 px: bảng thành thẻ.

## Phạm vi file

`app/assignments/*`, `app/materials/storage.py` (dùng lại), migration 0015, `app/notifications/service.py`, `apps/web/src/features/assignments/*`, `apps/web/src/pages/class/Assignments.tsx`, `CONTRACT_V0.md` (§5.2 bỏ câu "không nhận file", thêm giới hạn tệp).
