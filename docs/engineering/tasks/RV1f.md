# RV1f — Sửa giao diện, vận hành và tài liệu sau review sâu (16/12/2026)

- Nhánh `feat/RV1f-web-ops`, worktree `D:\Documents\DUT_LEARN\wt\RV1f`, tạo từ `main`.
- Chạy song song với RV1b (máy chủ). **Không** sửa `services/api/app/` ngoài `app/ops/`, không đổi schema hay API.
- Mục `RUN_DEV.md` của task này chỉ sửa các đoạn nêu dưới và **không thêm mục mới ở cuối file**; mục bằng chứng do Tech Lead ghi khi nghiệm thu.

## Phạm vi file

- `deploy/hf-space/build_space.ps1`, `deploy/hf-space/README.md`; script mới nếu cần, ví dụ `deploy/hf-space/export_materials.py`
- `services/api/app/ops/backup.py`, `services/api/tests/test_backup.py`
- `infra/docker-compose.yml`, `apps/web/Dockerfile`, `apps/web/nginx.conf`
- `apps/web/src/features/tutor/TutorPanel.tsx`, `apps/web/src/pages/Reader.tsx`, `apps/web/src/pages/class/Assignments.tsx` và test Vitest tương ứng
- `apps/web/e2e/global-setup.ts`, `apps/web/e2e/04-revoke.e2e.ts`, `apps/web/e2e/06-assignment.e2e.ts`, `apps/web/e2e/fake_llm.py`, `apps/web/e2e/helpers.ts`
- `apps/web/package.json`: trường `engines`
- `README.md`, `docs/engineering/RUN_DEV.md`

## F1 — Bản demo trực tuyến đóng gói cả học liệu không được công bố (P0)

- `build_space.ps1` **không** được chép nguyên `data/materials`.
- Thay bằng một bước xuất có danh sách cho phép: đọc DB nguồn (`DUT_DATABASE_URL`) và chỉ chép file của các version thỏa đủ ba điều kiện:
  - là `active_version_id` của material, với `status='published'`;
  - material có `visibility='students'`;
  - thuộc lớp `open`.
- Nếu có tham số `-Classes`, chỉ lấy các lớp được nêu.
- In danh sách đã chép (tiêu đề, `license_note`) và từ chối nếu một material không có `license_note`.
- Ghi rõ điều này trong `deploy/hf-space/README.md`.

## F3 — `build_space.ps1` có thể xóa nhầm cả repo (P1)

- Trước khi xóa nội dung `-Out`, phải kiểm cả ba điều kiện:
  - đường dẫn đã resolve không nằm trong repo, không phải thư mục gốc của ổ, không phải `$HOME`;
  - thư mục đã có sẵn file đánh dấu `.dutlearn-space` do chính script tạo ở lần chạy trước;
  - nếu thư mục đã tồn tại nhưng thiếu file đánh dấu thì từ chối, trừ khi thư mục rỗng.

## F2 — Khôi phục có thể ghi vào một DB khác với DB đã kiểm (P1)

- Trong `app/ops/backup.py restore`, khi dùng `--container`, trước khi ghi phải xác nhận rằng DB mà `pg_restore` trong container sẽ ghi và DB mà URL trỏ tới là **cùng một instance và cùng database**.
- Cách kiểm: so `SELECT system_identifier FROM pg_control_system()` và `current_database()` qua cả hai đường, tức là qua `psql` trong container và qua URL bằng SQLAlchemy.
- Khác nhau → từ chối, **kể cả khi có `--force`**.
- Thêm test (mock subprocess) cho trường hợp lệch.

## F4 — Câu trả lời vẫn hiện sau khi xác nhận nguồn đã thu hồi (P1)

- Khi mở trích dẫn nhận 410 (`source_revoked`) hoặc khi hỏi nhận 409/404 do nguồn hoặc quyền: ẩn ngay nội dung câu trả lời và các trích dẫn liên quan trong khung trợ giảng, rồi tải lại lịch sử từ máy chủ (nguồn sự thật) và hiển thị theo `source_withdrawn`.
- Thêm test Vitest.

## F5 — Mở trích dẫn sang học liệu khác làm mất cuộc trò chuyện (P1)

- `Reader.tsx` đang đặt `key` cho `TutorPanel` theo học liệu đang hiển thị.
- Sửa để khi đi theo trích dẫn sang học liệu B, khung trợ giảng **giữ phiên đang hỏi** của học liệu A, và nút "Quay lại câu trả lời" trở về đúng phiên đó.
- Phiên chỉ đổi khi người dùng chủ động mở học liệu khác từ danh sách.
- Thêm test Vitest.

## F6, F7 — Thời gian chờ của nginx và cấu hình timeout lệch nhau (P1)

- Thêm `location` riêng cho `POST /api/classes/*/practice/generate` với `proxy_read_timeout` ≥ 5 × `DUT_LLM_TIMEOUT_S` + `DUT_LLM_QUEUE_WAIT_S` + 30 s (tối đa 5 câu, mỗi câu một lần gọi).
- Web lấy `DUT_LLM_TIMEOUT_S` và `DUT_LLM_QUEUE_WAIT_S` từ **cùng nguồn với API**: `env_file: ../services/api/.env` (`required: false`), mặc định 90/30 nếu không có file.
  - Bỏ nội suy từ shell cho hai biến này, để API và nginx luôn dùng chung một giá trị.
  - Container web chỉ dùng hai biến này. Ghi chú trong compose rằng file chỉ chứa cấu hình dev.

## F8 — Kiểm tra DB của E2E bỏ sót tham số query (P1)

- `global-setup.ts` từ chối URL có query string, fragment, hoặc driver khác `postgresql+psycopg`.
- Điều kiện kiểm phải khớp hoàn toàn với `reset_db.py` và `e2e.ps1`.

## F9–F11, F17, F18 — Tài liệu cài đặt

- README "Chạy thử":
  - tách hai cửa sổ terminal, mỗi khối lệnh bắt đầu từ gốc repo;
  - thêm bước seed (`uv run python -m app.seed`, đặt `DUT_SEED_PASSWORD`);
  - thêm bước Ollama (`ollama pull qwen2.5:7b-instruct`).
- Sửa dòng "Trạng thái ngày 01/11/2026" thành trạng thái hiện tại. Viết ngắn, đúng sự thật: chức năng đã xong và đang thực nghiệm; không nêu số liệu chưa chốt.
- RUN_DEV:
  - ví dụ sao lưu và khôi phục lấy tên container bằng `docker compose -f infra/docker-compose.yml ps -q db`, không ghi cứng `dut_main-db-1`;
  - bước cài lại hướng dẫn cấu hình qua `services/api/.env`, không qua `.env` ở gốc repo;
  - mục kiểm tra khởi động chỉ tới `GET /api/health`, vì trang chủ không còn hiển thị trạng thái DB/Ollama.
- Phiên bản Node: README, RUN_DEV và `package.json` `"engines": {"node": ">=22.13"}` phải ghi thống nhất.

## F12 — Trang bài tập dùng vai trò của lớp trên URL (P2)

- `Assignments.tsx` kiểm `class_id` của bài tập trả về phải trùng lớp trên URL; lệch thì hiện trang không tìm thấy.
- Thêm test.

## F15, F16 — Làm chặt E2E

- 04: thêm ca thu hồi **trong lúc** LLM giả đang giữ câu trả lời.
  - Thêm chế độ `hold` cho `fake_llm.py`, nhả bằng `/__control`.
  - Kỳ vọng 409 `source_changed` và giao diện không hiện câu trả lời.
- 06: sau khi lưu điểm nháp và **trước** khi công bố, kiểm cả giao diện lẫn API của sinh viên: chưa thấy điểm hay nhận xét.

## Kiểm thử Codex chạy được

- `npm run lint`, `npm run typecheck`, `npx playwright test --list` (nếu được).
- Từ `services/api`: `uv run pytest tests/test_backup.py -q`, ruff, mypy.
- `python -m py_compile` cho script Python.
- `npm test` và E2E thật: Tech Lead chạy.

## Nghiệm thu (Tech Lead)

- Vitest, build và `./scripts/e2e.ps1` đạt hai lượt liên tiếp.
- `build_space.ps1` chạy thử ra một thư mục tạm: chỉ có học liệu được phép; `-Out` trỏ vào repo bị từ chối.
- Compose dựng lại: nginx nhận timeout từ `services/api/.env`.
- Codex review lại bản sửa ở chế độ read-only.
