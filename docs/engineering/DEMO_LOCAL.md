# Chạy demo DUTLearn tại máy

Dùng DB riêng cho buổi demo. Toàn bộ tài khoản và hoạt động được tạo là **Dữ liệu minh họa**.
Không dùng dữ liệu người thật. Học phần KTLT có sẵn sẽ được dùng lại.

1. Chuẩn bị Python 3.11, uv, Node.js, Docker và Ollama. Tại gốc repo:

   ```powershell
   $env:COMPOSE_PROJECT_NAME = 'dut_demo'
   $env:DUT_DB_PORT = '5435'
   $dbConnection = Read-Host 'Chuỗi kết nối PostgreSQL tới DB demo riêng (cổng 5435)' -AsSecureString
   $env:DUT_DATABASE_URL = [System.Net.NetworkCredential]::new('', $dbConnection).Password
   Remove-Variable dbConnection
   $env:UV_CACHE_DIR = 'D:/uv-cache'
   docker compose -f infra/docker-compose.yml up -d db
   cd services/api
   uv sync --frozen
   uv run alembic upgrade head
   ```

   Đợi DB healthy trước khi migrate. Chọn cổng chưa được worktree khác sử dụng.
   Chuẩn bị mô hình embedding theo cấu hình `DUT_EMBED_MODEL` khi xử lý PDF;
   đặt `HF_HOME` ở ổ D nếu cần. Ollama phục vụ trợ giảng tại `127.0.0.1:11434`:

   ```powershell
   ollama pull qwen2.5:7b-instruct
   ```

   Nếu Ollama chưa chạy, mở `ollama serve` ở cửa sổ riêng. Seed không gọi mô hình sinh.

2. Tại `services/api`, nhập ba mật khẩu khác nhau đôi một, mỗi mật khẩu tối thiểu 10 ký tự; không ghi vào mã hay tài liệu:

   ```powershell
   foreach ($name in @('DUT_DEMO_ADMIN_PASSWORD', 'DUT_DEMO_LECTURER_PASSWORD', 'DUT_DEMO_PASSWORD')) {
     $secret = Read-Host "Nhập $name (ít nhất 10 ký tự)" -AsSecureString
     [Environment]::SetEnvironmentVariable($name, [System.Net.NetworkCredential]::new('', $secret).Password, 'Process')
   }
   try {
     uv run python -m app.demo_seed --pdf D:\path\to\voer_giao_trinh_lap_trinh_can_ban.pdf
   } finally {
     Remove-Item Env:DUT_DEMO_ADMIN_PASSWORD, Env:DUT_DEMO_LECTURER_PASSWORD, Env:DUT_DEMO_PASSWORD
     Remove-Variable secret
   }
   ```

   PDF phải có lớp văn bản, được phép sử dụng. Có thể bỏ `--pdf`: seed cảnh báo và tạo
   các phần còn lại. Chạy lại không nhân đôi dữ liệu và giữ mật khẩu tài khoản đã có.
   Khi xử lý PDF thất bại, kiểm tra học liệu rồi chạy lại cùng lệnh.
   Tóm tắt cuối lệnh có email, mã lớp, liên kết `/lop/<class_id>` và số lượng dữ liệu.
   Bài 1 (bài đang mở để nộp trực tiếp) có hạn 14 ngày sau lần chạy seed; chạy lại seed khi hạn còn
   dưới 2 ngày sẽ dời hạn, để bài không hiện "Đã quá hạn" trong buổi demo.
   Thu hồi không hoàn tác được. Sau khi diễn tập bước thu hồi giáo trình, chạy lại đúng lệnh seed
   có `--pdf`: seed tải giáo trình lên thành phiên bản mới và công bố (khoảng 25 s với GPU).

3. Khởi động API và web trong hai cửa sổ, cùng cấu hình DB ở bước 1:

   ```powershell
   # Tại services/api; giữ mô hình trong GPU suốt buổi demo (mặc định 30m)
   $env:DUT_LLM_KEEP_ALIVE = '3h'
   uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

   ```powershell
   # Tại apps/web
   npm ci
   npm run dev
   ```

   Trước khi trình bày, làm nóng và tự kiểm đường demo (tại thư mục gốc repo, cùng cửa sổ có
   `DUT_DEMO_PASSWORD`): `./scripts/demo-warmup.ps1`. Script nạp mô hình vào GPU, hỏi một câu
   bằng `sv.bao` và **báo lỗi** nếu câu trả lời không dùng đúng mô hình, không có trạng thái
   `ok`, không có trích dẫn hoặc trích dẫn [1] không mở được (ví dụ chưa công bố giáo trình);
   đổi câu hỏi bằng `-Question '...'` nếu dùng học liệu khác. Chỉ bắt đầu khi dòng cuối là
   `Warm-up done`; câu trả lời thứ hai (đã nóng) thường dưới 2 giây.

   Mở `http://127.0.0.1:5173`. Các email có đuôi `@demo.dutlearn.local`:
   `quantri` (quản trị), `gv.chau` (giảng viên), `sv.thao`, `sv.duc`, `sv.bao`, `sv.anh`.
   `quantri` dùng `DUT_DEMO_ADMIN_PASSWORD`, `gv.chau` dùng `DUT_DEMO_LECTURER_PASSWORD`;
   các sinh viên dùng `DUT_DEMO_PASSWORD`. Warm-up vẫn dùng `sv.bao` với mật khẩu sinh viên.
   Dùng tài khoản `sv.anh` để thao tác trực tiếp vì chưa có bài nộp hay lượt luyện tập.
   Quản trị không được ghi danh vào lớp. Điểm 7,0 của Đức ở Bài 1 là nháp;
   chỉ giảng viên thấy. Câu luyện tập do giảng viên tạo; không có lịch sử chat AI giả.

Nếu cần xóa dữ liệu demo, dừng API/web và dựng lại **DB riêng dành cho demo**,
rồi migrate và seed lại. Kiểm tra đúng DB, project và volume trước khi thao tác;
không xóa DB đang dùng chung hay có dữ liệu cần giữ. Không có lệnh xóa tự động.
