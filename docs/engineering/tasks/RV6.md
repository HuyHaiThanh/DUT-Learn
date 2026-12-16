# RV6 — Gia cố bảo mật sau rà soát (xác thực, upload, header)

Nguồn: Codex rà soát bảo mật chỉ đọc ngày 17/12/2026. Tech Lead phân loại:

| Mục | Mức | Quyết định |
| --- | --- | --- |
| A. Upload multipart được phân tích trước khi kiểm phiên và trước giới hạn kích thước | P1 | Sửa |
| B. Đăng nhập: Argon2 chạy không giới hạn đồng thời (tốn RAM/CPU khi bị dội) | P1 | Sửa phần đồng thời. Giới hạn theo IP **không làm** (cần cấu hình proxy tin cậy theo từng cách triển khai) → ghi giới hạn. Khóa 5 lần sai theo email vẫn giữ (cố ý khóa tài khoản người khác là giới hạn đã biết). |
| C. Demo seed dùng một mật khẩu cho mọi vai trò | P2 | Sửa |
| D. Đổi mật khẩu không xoay token của phiên hiện tại | P2 | Sửa |
| E. Mật khẩu mới chấp nhận 1 ký tự | P2 | Sửa |
| F. Thiếu header bảo mật chung | P3 | Sửa ở mức không phá PDF.js (không đặt CSP đầy đủ) |

## A. Chặn upload trước khi phân tích body

- Thêm middleware ASGI thuần (không dùng `BaseHTTPMiddleware`) chỉ áp cho các route upload: `POST /api/classes/{id}/materials` và `POST /api/materials/{id}/versions` (khớp theo đường dẫn, tham số là UUID).
- Trước khi đọc body:
  1. Kiểm cookie phiên hợp lệ (dùng lại hàm tra phiên hiện có; phiên hết hạn/thu hồi/người dùng bị khóa → 401 `unauthorized` đúng định dạng lỗi chung). Kiểm CSRF header như hiện tại (403 `csrf_required`) trước cả tra phiên nếu thứ tự hiện có là vậy — giữ nguyên thứ tự mã lỗi hiện có của API.
  2. `Content-Length` vượt `max_upload_bytes + 1 MiB` (phần overhead multipart) → 413 `file_too_large` (dùng mã/thông báo hiện có của giới hạn 50 MiB nếu có).
  3. Không có `Content-Length` (chunked): đếm byte khi chuyển tiếp `receive`; vượt ngưỡng → dừng, trả 413.
- Quyền theo lớp vẫn kiểm ở router như cũ (middleware chỉ kiểm "đã đăng nhập").
- `deploy/hf-space/serve.py` dùng cùng app nên được hưởng middleware; kiểm lại.
- Test: không cookie + body lớn → 401 và **không** gọi parser (đo bằng monkeypatch parser hoặc đếm byte đã nhận < 64 KiB); Content-Length quá ngưỡng có phiên → 413 trước khi đọc body; chunked vượt ngưỡng → 413; upload hợp lệ vẫn 201; thiếu CSRF vẫn 403. Ít nhất các ca 401/413 phải thất bại trên mã cũ.

## B. Giới hạn đồng thời kiểm mật khẩu

- Semaphore toàn tiến trình cho `verify_password`/`hash_password` của đường đăng nhập, đổi mật khẩu, tạo/đặt lại mật khẩu (mặc định 2, cấu hình `DUT_PASSWORD_HASH_CONCURRENCY`). Chờ tối đa `DUT_PASSWORD_HASH_WAIT_S` (mặc định 5 s); hết thời gian → 429 `busy` (dùng mã hiện có nếu có, nếu không thì thêm `auth_busy`) với thông báo "Hệ thống đang bận, vui lòng thử lại sau ít phút." và header `Retry-After`.
- Không làm thay đổi thứ tự kiểm khóa tài khoản/dummy hash hiện có (chống dò email theo thời gian vẫn giữ).
- Test: giữ hết slot bằng hàm hash giả chặn → đăng nhập thứ ba nhận 429 có `Retry-After`; khi slot trả lại thì đăng nhập thành công; số lần sai không bị cộng khi trả 429.

## C. Mật khẩu demo theo vai trò

- `app/demo_seed.py`: đọc ba biến `DUT_DEMO_ADMIN_PASSWORD` (quantri), `DUT_DEMO_LECTURER_PASSWORD` (gv.chau), `DUT_DEMO_PASSWORD` (mọi sinh viên). Mỗi biến ≥ 10 ký tự; ba giá trị phải khác nhau đôi một; thiếu/trùng → thoát mã 1 với thông báo tiếng Việt, không mở kết nối DB.
- Chạy lại vẫn giữ mật khẩu tài khoản đã có (hành vi hiện tại).
- Cập nhật `docs/engineering/DEMO_LOCAL.md` (nhập ba mật khẩu, xóa biến sau khi chạy) và `scripts/demo-warmup.ps1` nếu cần (warm-up vẫn dùng sinh viên `sv.bao` với `DUT_DEMO_PASSWORD`).
- Test: thiếu một biến, trùng hai biến → lỗi; seed thành công thì admin chỉ đăng nhập được bằng mật khẩu admin, sinh viên không đăng nhập được admin bằng mật khẩu sinh viên.

## D. Xoay token khi đổi mật khẩu

- `auth/service.py` đổi mật khẩu: thu hồi mọi phiên khác như cũ **và** sinh token mới cho phiên hiện tại (thay `token_hash`, giữ hạn dùng theo chính sách hiện có), router đặt lại cookie (cùng cờ như khi đăng nhập).
- Test: token cũ sau đổi mật khẩu → 401; cookie mới dùng được; phiên khác bị thu hồi.

## E. Chính sách mật khẩu

- Mật khẩu **mới** (tạo người dùng, admin đặt lại, người dùng đổi) tối thiểu 10 ký tự, tối đa giữ nguyên 1024; không được toàn khoảng trắng. Schema đăng nhập giữ tối thiểu 1 (không lộ chính sách khi đăng nhập).
- Thông báo lỗi tiếng Việt qua cơ chế 422 hiện có. Web: form tạo/đặt lại/đổi mật khẩu hiển thị gợi ý "Ít nhất 10 ký tự" và chặn gửi khi ngắn hơn (kiểm `apps/web/src` để tìm form).
- Rà seed dev, E2E, test có tạo mật khẩu ngắn; sửa cho đủ dài.
- Test API và Vitest cho form.

## F. Header bảo mật

- Áp cho mọi response từ: nginx web (`apps/web/nginx.conf` hoặc template trong `apps/web/Dockerfile`, cả location `/api`), và `deploy/hf-space/serve.py`:
  - `X-Content-Type-Options: nosniff`
  - `Referrer-Policy: same-origin`
  - `X-Frame-Options: DENY` và `Content-Security-Policy: frame-ancestors 'none'; base-uri 'self'; object-src 'none'` (không thêm `script-src`/`style-src`).
- Không đặt HSTS ở mức ứng dụng (do tầng HTTPS quyết định) — ghi chú trong `DEPLOY_DEMO.md`.
- Test: test Python cho `serve.py` (TestClient) kiểm header trên `/`, một file tĩnh và một route `/api`. nginx: thêm kiểm vào test/script hiện có nếu có; nếu không, Tech Lead kiểm bằng compose thật.

## Hợp đồng

Cập nhật `docs/engineering/CONTRACT_V0.md`: chính sách mật khẩu (E), 429 khi bận kiểm mật khẩu (B), kiểm phiên và kích thước trước khi đọc body upload (A), xoay token khi đổi mật khẩu (D), header (F). Ghi giới hạn: không có giới hạn theo IP; khóa theo email có thể bị lợi dụng để khóa tạm tài khoản người khác.

## Ràng buộc chung

- Mã và commit tiếng Anh; thông báo người dùng tiếng Việt. Không đổi quyền lớp/truy xuất.
- Chạy được không cần DB: ruff, ruff format, mypy, pytest không cần DB, `npm run lint`, `npm run typecheck`, Vitest nếu sandbox cho phép. Ghi rõ phần chưa chạy và test nào đã chứng minh thất bại trên mã cũ.
