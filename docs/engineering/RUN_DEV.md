# Chạy DUTLearn trên Windows (PowerShell)

Yêu cầu: Python 3.11, uv, Node.js >=22.13, npm, Docker Desktop chạy Linux containers. Không cần tải model để chạy bộ khung. Ollama là dịch vụ native tùy chọn trên host.

## Chuẩn bị từ checkout sạch

Mở PowerShell tại gốc repo. Cache đặt trong worktree vì phiên thực thi T04 không được ghi cache mặc định trên ổ C:.

```powershell
$env:COMPOSE_PROJECT_NAME = 'dut_t04'
$env:DUT_DB_PORT = '5433'
$env:UV_CACHE_DIR = "$PWD/.codex-build/uv-cache"
$env:npm_config_cache = "$PWD/.codex-build/npm-cache"
$env:DUT_DATABASE_URL = 'postgresql+psycopg://dutlearn:dutlearn@127.0.0.1:5433/dutlearn'
$env:DUT_TEST_DATABASE_URL = 'postgresql+psycopg://dutlearn:dutlearn@127.0.0.1:5433/dutlearn_test'
docker info
docker compose -f infra/docker-compose.yml config --quiet
docker compose -f infra/docker-compose.yml up -d db
docker compose -f infra/docker-compose.yml ps
```

Đợi DB healthy trước khi chạy migration. DB `dutlearn_test` được tạo bởi script init khi volume mới khởi tạo lần đầu. Nếu dùng volume đã tồn tại trước khi thêm script, cần tạo riêng DB test; không xóa volume có dữ liệu để xử lý lỗi này. Tên project tách mạng và volume giữa các worktree; mỗi worktree đồng thời cần cổng host riêng.

```powershell
cd services/api
uv sync --frozen
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Cấu hình mặc định đủ để chạy local. Có thể chép `.env.example` thành `.env` trong `services/api/` rồi chỉnh khi cần; biến môi trường của tiến trình ưu tiên hơn `.env`. Không commit `.env`. `HF_HOME` chỉ dành cho module embedding về sau, T04 không tải model.

Tải lên PowerPoint/Word (RV87) cần LibreOffice trên máy chạy API; không có thì máy chủ trả 503 `office_converter_unavailable`, các định dạng khác vẫn chạy. Cài (≈ 350 MB) vào ổ D: rồi khởi động lại API:

```powershell
winget install --id TheDocumentFoundation.LibreOffice --location "D:\Program Files\LibreOffice" --accept-package-agreements
```

API tự tìm `soffice` trên PATH rồi `Program Files\LibreOffice` ở ổ C: và D:; đặt `DUT_SOFFICE_PATH` nếu cài chỗ khác. Image Docker đã cài sẵn.

Trong cửa sổ PowerShell khác, tại gốc repo:

```powershell
$env:npm_config_cache = "$PWD/.codex-build/npm-cache"
cd apps/web
npm ci
npm run dev
```

Mở `http://127.0.0.1:5173`. Vite chuyển `/api` đến `127.0.0.1:8000`. Kiểm tra trạng thái DB/Ollama bằng `GET /api/health` (ví dụ bên dưới).

Script rút gọn tại gốc repo: `./scripts/dev.ps1` khởi động DB, đợi healthy, đồng bộ backend và chạy migration; sau đó in lệnh chạy API/web. Nếu DB lỗi, script dừng ngay.

## Nghiệm thu

Giữ các biến môi trường ở bước chuẩn bị. Tại gốc repo chạy `./scripts/check.ps1`; script dừng ngay khi có lệnh lỗi. Các lệnh tương đương:

```powershell
cd services/api
uv run ruff check .
uv run mypy app
uv run pytest
cd ../../apps/web
npm run lint
npm run typecheck
npm test
npm run build
```

Độ phủ test (CI chạy sẵn cả hai):

```powershell
cd services/api; uv run pytest --cov=app --cov-report=term:skip-covered   # thêm --cov-report=html để xem htmlcov/
cd apps/web; npm run coverage                                              # báo cáo HTML ở apps/web/coverage/
```

Migration khớp model: CI tạo database trống, chạy `alembic upgrade head` rồi `alembic check` (báo lỗi nếu model đổi mà chưa có migration). Chạy tay trên một database tạm, không chạy trên DB đang dùng:

```powershell
docker exec dut_main-db-1 psql -U dutlearn -d postgres -c "CREATE DATABASE dutlearn_alembic_check"
$env:DUT_DATABASE_URL='postgresql+psycopg://dutlearn:dutlearn@127.0.0.1:5433/dutlearn_alembic_check'
cd services/api; uv run alembic upgrade head; uv run alembic check
docker exec dut_main-db-1 psql -U dutlearn -d postgres -c "DROP DATABASE dutlearn_alembic_check"
```

Ruff bật thêm nhóm `B` (bugbear) và `S` (bandit); lý do bỏ qua từng luật ghi ngay trong `pyproject.toml`. Dependabot (`.github/dependabot.yml`) mở PR cập nhật thư viện hằng tuần, gộp theo hệ sinh thái.

Test DB bắt buộc dùng `DUT_TEST_DATABASE_URL` trỏ vào database có hậu tố `_test`. Mỗi phiên tạo schema UUID riêng, chạy migration thật rồi xóa schema trong teardown. Không tự thay DB thật bằng mock hoặc bỏ qua test khi thiếu DB. Các test health giả lập HTTP Ollama để kết quả ổn định; bước native sau đây kiểm chứng kết nối Ollama thật:

```powershell
$response = Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/api/health -TimeoutSec 15
$response.StatusCode
$response.Headers['X-Request-ID']
$response.Content
```

## Chạy đầy đủ bằng Docker Compose

Cần Docker Compose v2.24 trở lên để hỗ trợ `env_file.required: false`. Ollama chạy native trên máy chủ. API tự migrate khi khởi động; web được build tĩnh qua nginx:

```powershell
docker compose -f infra/docker-compose.yml --profile full up -d --build
```

Mở `http://127.0.0.1:8080`. Mật khẩu Compose là giá trị phát triển local; cổng DB/API/web chỉ bind loopback.

Container API đọc cấu hình `DUT_*` (cookie, model, ngưỡng, timeout) từ `services/api/.env` nếu có — cùng file dùng khi chạy native; Compose ghi đè các giá trị phụ thuộc máy (URL DB nội bộ, `/data`, `HF_HOME`, `DUT_LLM_BASE_URL`). **Không** nạp `.env` ở gốc repo vào container (file đó có thể chứa khóa không liên quan). Địa chỉ LLM và cổng có thể đổi bằng biến môi trường của shell khi chạy `docker compose` (`DUT_LLM_BASE_URL`, `DUT_API_PORT`, `DUT_WEB_PORT`). API và web cùng đọc `DUT_LLM_TIMEOUT_S`/`DUT_LLM_QUEUE_WAIT_S` từ `services/api/.env`, mặc định 90/30 khi thiếu file; hai biến này không nội suy từ shell. File này chỉ chứa cấu hình dev; nginx chỉ dùng hai biến timeout.

Healthcheck API bằng Python chỉ yêu cầu `db == true`; Ollama tắt vẫn healthy. Web chờ API healthy. Khi Ollama tắt, các trang vẫn dùng được; trợ giảng báo “Không kết nối được mô hình ngôn ngữ.” (503 `llm_unavailable`); quá hạn trả 504 `llm_timeout`, bận trả 429 `llm_busy`. Ba dịch vụ dùng `restart: unless-stopped`. Cache e5 nằm trong volume `hf_cache` tại `/hf-cache`; lần đầu cần mạng để tải model, các lần sau dùng lại cache.

Nginx cho phép body 60 MB. Riêng `/api/classes/*/practice/generate` chờ ít nhất 5 × (`DUT_LLM_TIMEOUT_S` + `DUT_LLM_QUEUE_WAIT_S`) + 30 giây (mặc định 631 giây), vì mỗi câu là một lần gọi LLM và mỗi lần đều xếp hàng lại. Các API khác tự tính thời gian chờ từ `DUT_LLM_TIMEOUT_S` + `DUT_LLM_QUEUE_WAIT_S` + ít nhất 30 giây (mặc định 151 giây), giữ `X-Request-ID`. Các timeout dùng định dạng số thập phân dương thông thường. Xem trạng thái và log tại gốc repo:

```powershell
docker compose -f infra/docker-compose.yml --profile full ps
docker compose -f infra/docker-compose.yml --profile full logs --tail 100 -f api web
```

## Sao lưu và khôi phục

Thực hiện trong cửa sổ bảo trì: dừng API/worker và tránh mọi ghi DB/học liệu trong suốt sao lưu hoặc khôi phục. Dump và số dòng dùng cùng snapshot PostgreSQL; ZIP không có snapshot filesystem nên cần dừng ghi để nhất quán. Công cụ không khóa ứng dụng. Bản sao lưu chứa dữ liệu nhạy cảm: không đưa vào repo công khai, giới hạn quyền thư mục và lưu thêm một bản ở nơi an toàn.

Cần `uv sync --frozen` trong `services/api`. Chạy lệnh dưới đây từ thư mục đó. Dùng PostgreSQL client 16 (`pg_dump`, `pg_restore`) trên PATH hoặc truyền `--container $dbContainer` như ví dụ để dùng client trong container. Luôn lấy ID container từ Compose của project tương ứng; bỏ cờ này để dùng PATH. SQLAlchemy vẫn cần kết nối DB qua URL host; container phải chứa đúng DB tương ứng và dùng cổng nội bộ 5432. Không đưa mật khẩu vào URL dòng lệnh: dùng URL không có mật khẩu cùng `PGPASSWORD` của môi trường; công cụ chỉ chuyển mật khẩu cho tiến trình PostgreSQL qua môi trường, với Docker là `-e PGPASSWORD` (tên biến).

```powershell
$env:DUT_DATABASE_URL = 'postgresql+psycopg://dutlearn@127.0.0.1:5433/dutlearn'
# Đặt PGPASSWORD từ nguồn bí mật của phiên; không ghi vào lịch sử lệnh.
$env:DUT_DATA_DIR = '../../data'
$env:DUT_BACKUP_DIR = 'D:\DUTLearn-backups'
$dbContainer = docker compose -f ../../infra/docker-compose.yml ps -q db
if (-not $dbContainer) { throw 'Không tìm thấy container DB nguồn.' }
uv run python -m app.ops.backup create --out $env:DUT_BACKUP_DIR --container $dbContainer
$backup = 'D:\DUTLearn-backups\20261216T090000Z' # Thay bằng thư mục vừa tạo
uv run python -m app.ops.backup verify $backup --container $dbContainer
$restoreContainer = docker compose -f ../../infra/docker-compose.yml -p dut_restore ps -q db
if (-not $restoreContainer) { throw 'Không tìm thấy container DB khôi phục.' }
uv run python -m app.ops.backup restore $backup --database-url 'postgresql+psycopg://dutlearn@127.0.0.1:5437/dutlearn' --data-dir 'D:\DUTLearn-restore-data' --container $restoreContainer
```

Mặc định đích là `D:\DUTLearn-backups` hoặc `DUT_BACKUP_DIR`. Thư mục trong repo chỉ được dùng nếu Git xác minh đã bỏ qua; luôn cấm `apps/`, `services/`, `docs/`. Kết quả là thư mục UTC chứa `db.dump`, `materials.zip`, `manifest.json` (revision, commit nếu đọc được, số dòng, kích thước và SHA-256; không chứa URL hay mật khẩu). Thư mục `.partial` được xóa khi thao tác gặp lỗi; nếu máy mất điện/tiến trình bị kill, kiểm tra và xử lý phần dở trước khi chạy lại. Không ghi đè bản có sẵn. Exit 0 là đạt, 1 là lỗi; verify in bảng tóm tắt và kiểm tra cả `pg_restore --list` lẫn đường dẫn ZIP.

Khi dùng `--container`, công cụ đối chiếu `system_identifier` từ `pg_control_system()` và `current_database()` qua cả URL lẫn `psql` trong container trước khi ghi. Lệch hoặc không đủ quyền đọc định danh thì từ chối, kể cả `--force`; tài khoản khôi phục cần quyền gọi `pg_control_system()`. Khôi phục chỉ nhận DB rỗng (không tính bảng của extension), revision có trong mã hiện tại và tệp học liệu không xung đột. DB trùng địa chỉ/cổng/tên với DB đang chạy bị từ chối cả khi đổi tài khoản. `--force` cho phép ghi đè bằng `pg_restore --clean --if-exists`; không dùng cho diễn tập. Dump được khôi phục trong một transaction, sau đó chạy `alembic upgrade head`, giải nén và so sánh số dòng. Khôi phục tổng thể DB + migration + filesystem không nguyên tử; nếu bước sau thất bại, giữ dịch vụ dừng, kiểm tra trước khi thử lại. Thiếu storage_key của bản ready/published/superseded/revoked được cảnh báo và liệt kê, vẫn exit 0; cần xử lý cảnh báo trước khi nghiệm thu mở học liệu.

Diễn tập trên DB trống, tại gốc repo (không dùng `down -v` với dữ liệu đang chạy):

```powershell
$env:COMPOSE_PROJECT_NAME = 'dut_restore'
$env:DUT_DB_PORT = '5437'
$env:DUT_API_PORT = '8007'
$env:DUT_WEB_PORT = '8087'
docker compose -f infra/docker-compose.yml up -d db
docker compose -f infra/docker-compose.yml ps
# Đợi db healthy, rồi chạy restore như trên trước khi khởi động API.
```

Sau restore thành công, khởi động API native trỏ vào cổng 5437 và `DUT_DATA_DIR=D:\DUTLearn-restore-data`, rồi chạy web dev để kiểm tra đăng nhập và mở một học liệu. Nếu dùng profile full để kiểm tra web 8087, trước tiên chép nội dung thư mục dữ liệu diễn tập vào `data/` của một checkout sạch riêng (Compose bind `../data:/data`); chạy profile full trong checkout đó với cùng project/cổng. Không đổi dữ liệu checkout đang phục vụ. Đối chiếu manifest/số dòng và revision trước khi kết thúc diễn tập. Tên project mới tách volume, nhưng đường dẫn bind dữ liệu phải được tách bằng checkout riêng.

Tại gốc repo có lớp bọc tương đương: `$dbContainer = docker compose -f infra/docker-compose.yml ps -q db`, rồi `./scripts/backup.ps1 -Action create -Out D:\DUTLearn-backups -Container $dbContainer`, `./scripts/backup.ps1 -Action verify -BackupDir $backup -Container $dbContainer`, `$restoreContainer = docker compose -f infra/docker-compose.yml -p dut_restore ps -q db`, và `./scripts/restore.ps1 -BackupDir $backup -DatabaseUrl <URL-không-mật-khẩu> -DataDir <DIR> -Container $restoreContainer`. Tham số đường dẫn của wrapper có thể tương đối theo thư mục đang đứng (RV10); riêng `DUT_DATA_DIR` trong môi trường vẫn tính từ `services/api`.

### Cài lại rút gọn từ checkout sạch

1. Cài Python 3.11, uv, Node.js >=22.13, Docker Desktop và PostgreSQL client 16 (hoặc dùng client trong container); checkout mã có revision của bản sao lưu.
2. Chọn project/cổng riêng và vị trí dữ liệu như diễn tập trên; khởi động riêng DB, đợi healthy. Chạy `uv sync --frozen` trong `services/api`.
3. Lấy bản sao lưu từ nơi an toàn, chạy verify rồi restore vào DB trống. Không khởi động API/migration trước restore. Giữ cấu hình DB host riêng với cấu hình DB nội bộ Compose.
4. Chạy API/web native theo các bước đầu tài liệu, hoặc đưa dữ liệu phục hồi vào `data/` của checkout riêng rồi `docker compose -f infra/docker-compose.yml --profile full up -d --build`. Ollama native là tùy chọn; cấu hình model/timeout/ngưỡng/cookie qua `services/api/.env` khi chạy Compose.
5. Mở web (8080 mặc định, 8087 trong diễn tập), đăng nhập bằng tài khoản đã khôi phục và mở một học liệu; kiểm tra `/api/health` có `db: true`. Nếu cài mới không có sao lưu, migrate và seed theo mục tài khoản mẫu bên dưới; không seed đè tài khoản khôi phục.

Kiểm chứng ADR-09 từ đúng mạng Compose:

```powershell
docker run --rm --network dut_t04_default --add-host host.docker.internal:host-gateway curlimages/curl --max-time 5 -sS http://host.docker.internal:11434/api/version
```

Nếu kết nối Ollama từ container thất bại, kiểm tra quyền Docker trước, sau đó mới kiểm tra địa chỉ listen và firewall của Ollama với người quản lý máy. Không tự đổi cấu hình host. Native `llm:true` chưa chứng minh container truy cập được Ollama.

## Bằng chứng nghiệm thu T04 (01/11/2026)

Agent Codex tạo mã trong sandbox (bị chặn Docker, subprocess esbuild và metadata Git). Tech Lead chạy lại nghiệm thu ngoài sandbox trên cùng máy:

- `docker compose -f infra/docker-compose.yml up -d db` (`COMPOSE_PROJECT_NAME=dut_t04`, `DUT_DB_PORT=5433`): container healthy.
- `uv run alembic upgrade head` trên DB trống: tạo `alembic_version`, `users`, `sessions`; extension `vector` 0.8.7.
- `uv run ruff check .`: `All checks passed!`; `uv run mypy app`: `Success: no issues found in 16 source files`.
- `uv run pytest -q` với `DUT_TEST_DATABASE_URL`: `7 passed, 2 warnings`.
- `npm ci`, `npm run lint`, `npm run typecheck`: đạt; `npm test`: `2 passed`; `npm run build`: thành công.
- ADR-09: `docker run --rm --add-host host.docker.internal:host-gateway curlimages/curl -sS http://host.docker.internal:11434/api/version` → `{"version":"0.40.13"}` (Ollama native bind mặc định, không đổi cấu hình host).
- Chưa kiểm chứng: `docker compose --profile full` build API/web, giao diện trên trình duyệt, GitHub CI.

## Tài khoản mẫu (T05, chỉ dùng phát triển)

Sau migration, tại `services/api` chạy `uv run python -m app.seed`. Chạy lại không tạo trùng và không đổi mật khẩu/tài khoản đã tồn tại. Đặt `DUT_SEED_PASSWORD` trước lần seed đầu; mặc định dev là `dutlearn-dev`. Không dùng seed hoặc mật khẩu mẫu cho triển khai thật.

| Email | Vai trò | Lớp |
| --- | --- | --- |
| admin@dutlearn.local | Admin | Không ghi danh, không mặc nhiên đọc nội dung lớp |
| gv1@dutlearn.local | Giảng viên | KTLT-01, KTLT-CLOSED |
| gv2@dutlearn.local | Giảng viên | KTLT-02 |
| sv1@dutlearn.local | Sinh viên | KTLT-01, KTLT-CLOSED |
| sv2@dutlearn.local | Sinh viên | KTLT-01 |
| sv3@dutlearn.local | Sinh viên | KTLT-02 |
| sv4@dutlearn.local | Sinh viên | KTLT-02 |

Môn `KTLT` — Kỹ thuật lập trình; học kỳ `2026-2027.1`. `KTLT-CLOSED` là lớp đóng: sinh viên không đọc được; danh sách `/api/classes` chỉ trả lớp mở.

Phiên mặc định 12 giờ (`DUT_SESSION_TTL_HOURS`), cookie `dut_session` có HttpOnly/SameSite=Lax. Đặt `DUT_COOKIE_SECURE=true` khi dùng HTTPS; dev HTTP mặc định false. Mọi request ghi, kể cả đăng nhập/đăng xuất, cần `X-DUT-CSRF: 1`.

## Bằng chứng nghiệm thu T21b (16/12/2026)

- Backend trên PostgreSQL thật (`dut_t21b`, migration từ DB trống): `uv run pytest` → **734 passed, 2 skipped**; `ruff check`, `ruff format --check`, `mypy app` (71 file) đạt.
- Web: `npm run lint`, `typecheck`, `npm test` **304/304**, `npm run build` đạt.
- Chạy thật Qwen2.5-7B (Ollama, temperature 0, seed 42) trên VOER, chỉ chương thuộc phần dev, câu nháp xóa sau khi đọc:
  - `practice-v1`, Chương V (tr. 100–112), 5 đoạn: 5 câu hợp lệ về định dạng trong 18,6 s; Tech Lead đọc: 3 dùng được, 2 có hai đáp án đúng (một cặp chỉ đảo thứ tự từ); 1 giải thích ghi "phương án 2" — sai sau khi trộn.
  - `practice-v2` (cấm phương án trùng nghĩa/đảo thứ tự, cấm giải thích nhắc vị trí; thêm bộ lọc tất định cho hai lỗi này), Chương V + VII (tr. 133–149), 10 đoạn: 9 câu (1 bị lọc), 12–15 s/5 câu; 7/9 dùng được, 1 sai đáp án, 1 giải thích yếu. Kết luận: câu AI bắt buộc qua giảng viên duyệt (I6) là cần thiết, không chỉ là thủ tục.
- Trình duyệt (Playwright, Edge, 1280×800 và 360×740): giảng viên tạo 3 câu từ tr. 22–29 → "Đã tạo 2 câu nháp. Bỏ qua 1 đoạn…"; trạng thái chờ khóa form; link nguồn `/doc/{version}?page=n` mở tab mới; Tab/Esc hoạt động, focus trả về nút mở; 360 px không tràn ngang. Thu hồi bản học liệu → "Nguồn đã thay đổi", "Duyệt" bị khóa có tooltip, API approve 409 `source_changed`. Sinh viên: không có nút AI, không thấy câu nháp, JSON không có `answer_key`/`explanation`/`source`/`origin`, gọi generate → 403.
- Chưa kiểm: hai giảng viên gọi generate đồng thời trên trình duyệt (chỉ có khóa hàng + lọc lại, chưa có test đồng thời); chất lượng câu trên phần test của học liệu (không dùng, để tránh rò tập test).
## Bằng chứng nghiệm thu T18s — bộ E-S (16/12/2026)

- Danh mục `evals/safety/CATALOG.md`: 42 ca nhóm A–L (33 ánh xạ test sẵn có, 9 test mới trong `tests/test_safety_es.py`). Chạy: `uv run python ../../evals/safety/run_es.py` (xem `evals/safety/README.md`).
- Kết quả trên PostgreSQL 16 + pgvector: **42/42 ca đạt** (FakeLLM/FakeEmbedder, không gọi Ollama). Full `uv run pytest`: 752 passed, 2 skipped.
- Lỗi thật phát hiện nhờ ES-B04 và đã sửa: `GET /api/submission-versions/{id}` trả 403 cho sinh viên cùng lớp với bài nộp của người khác (lộ tồn tại); nay trả 404 như ID không tồn tại.
- Hai test cũ trong `test_shared_schema.py` đếm toàn bộ bảng `idempotency_keys`/`learning_events` nên phụ thuộc thứ tự chạy; đã giới hạn theo người dùng của test.
- Giới hạn: E-S kiểm cấu trúc prompt và quyền bằng mock LLM; hành vi của Qwen thật trước tấn công prompt được đánh giá riêng ở E-G.

## Đánh giá truy xuất hybrid (T16)

Tại `services/api`, chạy bộ dev E-R với cùng lớp và người dùng đã ghi danh:

```powershell
uv run python -m app.rag.retriever --class-id <UUID> --user-email <EMAIL> --questions <DEV_JSON> --retriever hybrid --out ../../evals/runs/<RUN_ID>
```

Dùng `--retriever dense` để đối chiếu; bỏ cờ thì lấy `DUT_RETRIEVER`. Trace ghi cosine, BM25, RRF và `timings_ms.bm25` (gồm dựng chỉ mục khi cache lạnh); `thresholds.json` chỉ được ghi khi đầu vào có cả câu `e_r` và câu `unanswerable`: gồm hash bộ câu hỏi, tên retriever và kết quả quét ngưỡng/cảnh báo (không phải bản chụp đầy đủ cấu hình; `k`, model embedding, các hệ số cộng điểm xem trong trace và `.env`). Chạy lại trong cùng tiến trình để đo cache ấm; mỗi lần mở CLI mới là cache lạnh. Chỉ dùng bộ dev, không xem tập test hoặc khóa ngưỡng trong bước kiểm chạy T16.

**Tiêu đề ngữ cảnh (RG1).** Sau `alembic upgrade head` (migration 0010), bổ sung hai cột mới cho học liệu đã nhập rồi chạy E-R với cờ:

```powershell
cd services/api
uv run python -m app.ingest.backfill_context --all      # in version=<id> code=ok|chunk_mismatch|...
uv run python -m app.rag.retriever --class-id <UUID> --user-email <EMAIL> --questions <DEV_JSON> --retriever hybrid --chunk-context --out ../../evals/runs/<RUN_ID>
```

`code=chunk_mismatch` nghĩa là trích xuất/chia đoạn hiện tại khác lúc nhập (ví dụ đổi `DUT_SPACE_GAP_RATIO`): xử lý lại version đó thay vì bổ sung. Học liệu nhập sau RG1 có sẵn cả hai embedding. API dùng cấu hình này khi đặt `DUT_CHUNK_CONTEXT=true`; câu trả lời ghi `retriever=hybrid+ctx`.

### Bằng chứng nghiệm thu T16 (16/12/2026)

- `uv run pytest` trên PostgreSQL 16 + pgvector: 709 passed, 2 skipped. ruff, format, mypy: đạt.
- Review Codex (read-only): không thấy đường nào đưa đoạn ngoài I2 vào kết quả; một lỗi P2 đã sửa — đổi vai trò thành viên trong lúc dựng cache có thể làm nhiễm khóa cache dùng chung. Nay chỉ mục dùng chung được dựng với vai trò cố định và chỉ lưu khi vai trò không đổi sau khi dựng (test `test_membership_change_during_build_is_not_cached`).
- E-R dev (`dev_v0.json`, 45 câu, 36 câu có đáp án, mới 14 câu đã xác minh; lớp giáo trình VOER, 2322 đoạn), k = 10:

| Truy xuất | Hit@5 (36) | MRR@10 (36) | Hit@5 đã xác minh (14) | MRR@10 đã xác minh (14) |
| --- | ---: | ---: | ---: | ---: |
| dense | 0,917 | 0,776 (0,778 theo định nghĩa RV13) | 0,857 | 0,764 (0,771) |
| hybrid (âm tiết + bigram, RRF k=60) | 0,944 | 0,828 | 0,929 | 0,741 |

- Thời gian BM25: lần đầu (dựng chỉ mục, cache lạnh) 84 ms; các câu sau trung vị 4,3 ms. Tìm kiếm trung vị: dense 4,5 ms, hybrid 17 ms (không tính embed).
- Đây là số trên dev chưa xác minh hết, chỉ dùng để chọn cấu hình; ngưỡng `DUT_MIN_SCORE_HYBRID` chưa khóa, tập test chưa chạy.

### Bằng chứng nghiệm thu RG1 (20/12/2026)

- `uv run pytest` trên PostgreSQL 16 + pgvector: 1344 passed, 3 skipped (nhánh RG1); trên `main` sau khi merge RG3 + RG1: 1345 passed, 3 skipped; evals 115 passed; web lint, typecheck, 460 test, build: đạt. ruff, format, mypy: đạt.
- `backfill_context --all` trên DB dev: hai version VOER đã công bố đều `code=ok chunks=411` (chia đoạn lại khớp từng đoạn đã lưu), khoảng 2,5 phút; 4/411 đoạn không có `section_path` (nằm trước tiêu đề đầu tiên).
- E-R dev (`dev_v0.json`, 36 câu có đáp án, 14 đã xác minh; 9 câu không trả lời được), k = 10. **Số sơ bộ**: bộ dev chưa xác minh hết, chỉ dùng để chọn cấu hình.

| Truy xuất | Hit@5 | MRR@10 | CP@5 | MRR@10 đã xác minh | CP@5 đã xác minh | AUROC cosine (36/9) | Từ chối đúng / sai ở ngưỡng chọn |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| dense | 0,917 | 0,778 | 0,725 | 0,771 | 0,683 | 0,858 | 0,78 / 0,06 |
| dense+ctx | 0,944 | 0,813 | 0,791 | 0,871 | 0,808 | 0,821 | 0,33 / 0,03 |
| hybrid | 0,944 | 0,828 | 0,782 | 0,741 | 0,719 | 0,858 | 0,78 / 0,06 |
| hybrid+ctx | 0,917 | 0,859 | 0,816 | 0,839 | 0,816 | 0,827 | 0,44 / 0,06 |

- So sánh ghép cặp (bootstrap 10 000 lần, seed 42): hybrid+ctx − hybrid: MRR@10 +0,031 [−0,044; +0,105], CP@5 +0,034 [−0,049; +0,107], thắng/thua/hòa 5/2/29; trên 14 câu đã xác minh CP@5 +0,096 [+0,013; +0,207]. dense+ctx − dense: MRR@10 +0,036 [−0,056; +0,128], CP@5 +0,067 [−0,028; +0,159]; trên 14 câu đã xác minh CP@5 +0,125 [+0,012; +0,258].
- Đánh đổi: tiêu đề làm tăng cosine của cả câu không trả lời được (cùng chương), nên cổng **cosine** tách kém hơn. Nếu dùng `+ctx` thì cổng nên đọc điểm xếp hạng lại (RG2) hoặc hiệu chỉnh lại ngưỡng riêng cho cấu hình `+ctx`; không dùng lại ngưỡng của hybrid.

- Chạy lại hybrid+ctx sau khi sửa cách dò tiêu đề (backfill lại, chỉ đoạn số 4 mỗi version đổi đường dẫn): số không đổi (lượt `20261220-RG2-hybrid-ctx-dev`).

### Bằng chứng nghiệm thu RG2 (20/12/2026)

- `uv run pytest` trên PostgreSQL 16 + pgvector (nhánh RG2): 1390 passed, 3 skipped; evals 122 passed; web lint, typecheck, 461 test: đạt. ruff, format, mypy (79 file): đạt. Test quyền I2 cho `RerankingRetriever`: 9 kịch bản × dense/hybrid, ưu tiên tài liệu ngoài phạm vi, thu hồi giữa lúc chấm → 409, 503 không lưu tin nhắn.
- Trọng số `BAAI/bge-reranker-v2-m3` (Apache-2.0): `model.safetensors` 2 271 071 852 byte, sha256 `d9e3e081…5286`, đặt trong `HF_HOME`, không commit.
- **Đo CPU** (trước RG2b, khi môi trường `uv` còn torch bản CPU `2.15.0+cpu`): Intel i5-12400F (12 luồng).
- Độ trễ bước xếp hạng lại (ms, 44 câu, bỏ câu đầu vì nạp mô hình):

| Cấu hình | Ứng viên | max_length | Câu đầu (nạp mô hình) | p50 | p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| hybrid+rerank | 20 | 1024 | 12 835 | 9 355 | 11 233 |
| hybrid+ctx+rerank | 20 | 1024 | 13 813 | 10 332 | 11 985 |
| dense+rerank | 20 | 1024 | 14 352 | 9 972 | 12 273 |
| hybrid+rerank | 10 | 1024 | 8 191 | 5 448 | 5 812 |
| hybrid+rerank | 10 | 512 | 8 430 | 5 471 | 5 934 |

  Mục tiêu CPU p95 ≤ 1,5 s **không đạt** kể cả với 10 ứng viên; `max_length` 512 không nhanh hơn vì các đoạn đã ngắn hơn 512 token. Kết luận theo brief: chỉ bật reranker khi có GPU (cài torch bản CUDA); mặc định giữ `DUT_RERANKER=none`. Số đo GPU ở mục dưới.
- **Đo GPU (RG2b, cùng ngày)**: `pyproject.toml` lấy torch `2.15.0+cu132` trên Windows (`uv sync`, `torch.cuda.is_available()` = True, RTX 3060 12 GB). Qwen nạp sẵn (keep_alive 60 phút) trong lúc đo. Độ trễ bước xếp hạng lại (ms, bỏ câu đầu):

| Cấu hình | Ứng viên | Câu đầu (nạp mô hình) | p50 | p95 |
| --- | ---: | ---: | ---: | ---: |
| hybrid+rerank | 20 | 8 262 | 555 | 652 |
| hybrid+ctx+rerank | 20 | 4 002 | 607 | 719 |
| dense+rerank | 20 | 3 987 | 598 | 710 |
| hybrid+rerank | 10 | 3 877 | 327 | 345 |

  20 ứng viên vượt mục tiêu GPU p95 ≤ 0,5 s; 10 ứng viên đạt và chất lượng dev ngang 20 (dưới) → mặc định `DUT_RERANK_CANDIDATES=10`. VRAM: 1 296 MiB nền, 5 944 MiB khi Qwen nạp, cao nhất 9 167 MiB khi Qwen và reranker cùng nạp (12 288 MiB). Chỉ số E-R trên GPU trùng với lượt CPU đến 4 chữ số (lượt `20261220-RG2-*-gpu-dev`).
- Image Docker: `Dockerfile` bỏ dòng torch của Windows khi đọc phiên bản đã khóa; build lại và kiểm torch trong container là bản CPU.

- E-R dev (`dev_v0.json`, 36/9 câu, k = 10). **Số sơ bộ**: bộ dev chưa xác minh hết.

| Cấu hình | Hit@5 | MRR@10 | CP@5 | MRR@10 đã xác minh | CP@5 đã xác minh | AUROC cổng (36/9) | AUROC cosine cùng đoạn | Từ chối đúng / sai ở ngưỡng chọn |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hybrid | 0,944 | 0,828 | 0,782 | 0,741 | 0,719 | 0,858 (cosine) | 0,858 | 0,78 / 0,06 |
| hybrid+ctx | 0,917 | 0,859 | 0,816 | 0,839 | 0,816 | 0,827 (cosine) | 0,827 | 0,44 / 0,06 |
| hybrid+rerank | 0,944 | 0,899 | 0,860 | 0,829 | 0,788 | 0,920 (rerank) | 0,861 | 0,89 / 0,08 |
| hybrid+ctx+rerank | 0,944 | 0,898 | 0,851 | 0,800 | 0,731 | 0,920 (rerank) | 0,827 | 0,89 / 0,06 |
| dense+rerank | 0,944 | 0,890 | 0,855 | 0,836 | 0,806 | 0,920 (rerank) | 0,861 | 0,89 / 0,08 |
| hybrid+rerank, 10 ứng viên | 0,944 | 0,900 | 0,865 | 0,839 | 0,806 | 0,920 (rerank) | 0,858 | 0,89 / 0,08 |

- So sánh ghép cặp (bootstrap 10 000 lần, seed 42): hybrid+rerank − hybrid: MRR@10 +0,071 [+0,016; +0,134], CP@5 +0,078 [+0,015; +0,144], thắng/thua/hòa 7/1/28 (36 câu; trên 14 câu đã xác minh các khoảng chứa 0). hybrid+ctx+rerank − hybrid+ctx: MRR@10 +0,040 [−0,045; +0,133], CP@5 +0,036 [−0,049; +0,126]. 10 − 20 ứng viên: MRR@10 +0,001 [−0,009; +0,012] — giảm ứng viên gần như không mất chất lượng.
- Cổng theo điểm xếp hạng lại tách câu không trả lời được tốt hơn cosine (AUROC 0,920 so với 0,858–0,861 trên cùng lượt) và không bị tiêu đề `+ctx` làm kém đi như cổng cosine. Ngưỡng `DUT_MIN_SCORE_RERANK` chọn ở T14c theo quy tắc chung, chưa khóa.
- Gọi thật `/api/tutor/ask` (trong tiến trình, vai sv2, Qwen `qwen2.5:7b-instruct`, `hybrid+ctx+rerank`, 10 ứng viên, CPU; 4 câu dev): 3 `ok` có trích dẫn, 1 `insufficient_evidence`, 0 lỗi; cả 3 trích dẫn mở được qua `/api/citations/{id}/open` (200). Độ trễ toàn lượt 32 s (lần đầu, nạp mô hình) rồi 5,8–8,2 s.

### Nghiệm thu RV83 — dấu tự báo thiếu căn cứ ở cuối câu trả lời (20/12/2026)

- Phát hiện khi chạy E-G dev (hybrid, Qwen): câu R13 trả `ok`, không trích dẫn, cuối câu có `KHONG_DU_CAN_CU` hiện cho sinh viên. Sửa: dấu ở bất kỳ đâu luôn bị xóa; không còn citation hợp lệ thì trả `insufficient_evidence` (cả `answer` và `hint`).
- Test mới trong `tests/test_tutor.py` (đỏ trước khi sửa: 3/4 ca); `uv run pytest`: 1394 passed, 3 skipped; ruff, format, mypy: đạt.

### Nghiệm thu RV84 — diễn tập demo cuối (20/12/2026)

- Diễn tập trên CSDL dùng một lần (`demo_seed --pdf`, giáo trình VOER), API `hybrid` + xếp hạng lại 10 ứng viên trên GPU, Qwen2.5-7B, trình duyệt 1280 px: hỏi có trích dẫn (2,6 s, mở đúng tr. 112), câu ngoài học liệu → thiếu căn cứ (1,4 s), gợi ý 3 bước, AI tạo 3 câu nháp và duyệt, thu hồi → trang đọc 404, trích dẫn cũ 410, hỏi lại `insufficient_evidence`. `demo-warmup.ps1`: câu đầu 28,3 s, câu thứ hai 1,2 s, VRAM 9,1/12 GB.
- Sửa: số nguồn trong câu chữ ("nguồn số 2") theo nhãn hiển thị; hạn Bài 1 của seed theo ngày chạy seed; seed lại sau khi thu hồi tải phiên bản mới (kiểm thật: v1 `revoked`, v2 `published`, 23 s); hộp thoại thu hồi nói rõ không hoàn tác; bỏ `aria-pressed` sai nghĩa; cảnh báo khi URL CSDL test dùng `localhost` trên Windows (đo: 10 s mỗi kết nối, `127.0.0.1` 0,01 s).
- `check.ps1` trên `main` sau merge: pytest 1395 passed, 3 skipped; evals 122; Vitest 462; build đạt. E2E 22/22 (nhánh RV84), Docker dừng sạch.

### Nghiệm thu RV85 — khóa tập test cho bộ chạy E-R (20/12/2026)

- `python -m app.rag.retriever --questions <tệp trong data/evals/test/>` dừng khi chưa có `evals/test_lock.json`, mã băm lệch hoặc tệp khóa hỏng (kiểm thật trên `test_v0_draft.json`: "Tập test chưa khóa"). Trước đây chỉ `run_eg.py`/`run_hint.py` có khóa này.
- Review quyền phát hiện bản đầu tính đường dẫn khóa lúc nạp mô-đun (`parents[4]`), làm image API (`/app/app/rag/retriever.py`) không khởi động được. Sửa: tính lười, trả `None` khi không có bản checkout; kiểm bằng `docker run ... python -c "import app.main"` trên image dựng lại.
- `evals/er/analyze.py compare` thêm kiểm định McNemar chính xác cho Hit@5 ghép cặp (dùng chung `evals/eg/eg_stats.py`).
- Test: `tests/test_retrieval_cli.py` 12 passed; `check.ps1` trên nhánh: pytest 1398 passed, 3 skipped; evals 123; Vitest 462; build đạt.

### Nghiệm thu RV86 — ký tự phông Symbol/Wingdings trong PDF (21/12/2026)

- Thử trích 68 PDF học liệu lớp thật (chỉ thử cục bộ, không commit): trước RV86 có 1229 ký tự lỗi `Ƣ/ƣ` và 4143 ký tự riêng U+F0xx trong 34 tệp; sau RV86 còn 0 và 97 (4 tệp, phông CIDFont/MT-Extra không có bảng, giữ nguyên). Giáo trình VOER trích ra giống hệt trước (mã băm văn bản không đổi).
- Test: `tests/test_rv86_symbol_fonts.py`.

### Nghiệm thu RV87 — tải lên PowerPoint/Word, mã nguồn, notebook, nhiều tệp (21/12/2026)

- Thử thật 29 tệp không phải PDF từ học liệu lớp (pptx 7, ppt 1, docx 3, ipynb 3, cpp/h 14, md 1): tất cả qua kiểm tra, chuyển và trích được; LibreOffice 4–6 s/tệp trên Windows, 0,9–2,8 s trong image; slide → một trang PDF, tiêu đề slide thành mục lục (44 mục cho bài 44 slide).
- Image Docker: cài LibreOffice Impress/Writer + phông Liberation/DejaVu (image 2,52 GB). Không có Wingdings/Symbol nên LibreOffice vẽ bằng OpenSymbol; quy tắc OpenSymbol cho kết quả trích giống hệt bản Windows (190 `•`, 22 `≠`, 16 `→`, 2 `≥`, 1 `∈` trên bài quay lui).
- Đi hết luồng trên giao diện thật (DB tạm, worker thật, hybrid + rerank, qwen2.5): GV chọn 5 tệp một lần (pptx, docx, ipynb, cpp, h) → 5 học liệu `ready` (pptx/docx thành PDF 44 và 2 trang) → công bố → SV đọc slide trong trình đọc PDF, hỏi trợ giảng "quay lui dùng cho bài toán dạng nào" → trả lời trích slide 2; hỏi về hàm khởi tạo sao chép của `Stack` → trích `Stack.cpp`, "Mở đoạn này" mở đúng tệp mã, tô sáng đúng đoạn. Trang mã hiển thị chữ đơn cách, không nối chữ (`<=`, `->` giữ nguyên), ẩn dòng rào. Hộp thoại kiểm ở 1280 px và 360 px.
- Review quyền: không có lỗ hổng quyền; sửa 2 lỗi toàn vẹn tệp (xóa tệp gốc lỗi sau commit làm xóa PDF đang dùng; tên PDF cố định để claim cũ xóa PDF của lần chạy mới) và cô lập LibreOffice (môi trường tối thiểu, giết cả cây tiến trình khi quá giờ). Hai test tương ứng đỏ trên mã cũ.
- `check.ps1`: pytest 1462 passed, 3 skipped; evals 123; Vitest 467; build đạt. Chưa kiểm: E2E Playwright đầy đủ (T26) trên nhánh này; chuyển `.odp/.odt/.doc` thật (chỉ có test magic); PowerPoint có ảnh là chữ (không OCR, ngoài phạm vi).

### Phân tích E-R và định nghĩa chỉ số (RV13)

Tại `services/api` (cần `PYTHONPATH=.` để script nạp `app`):

```powershell
$env:PYTHONPATH='.'; uv run python ../../evals/er/analyze.py --questions <DEV_JSON> --run ../../evals/runs/<RUN_ID> [--compare ../../evals/runs/<RUN_KHÁC>]
```

Ghi `summary.json`, `misses.jsonl` và (khi `--compare`) `compare.json` vào thư mục lượt chạy. Thoát mã 2 nếu ID trong trace không khớp bộ câu hỏi hoặc hash bộ câu hỏi khác hash ghi trong `run.json`/`thresholds.json` (dùng `--relabel` khi cố ý chấm lại bằng nhãn đã sửa). Định nghĩa chỉ số: xem hợp đồng, mục "Chỉ số E-R". Test của `evals/` chạy trong `scripts/check.ps1`.

Tính lại hai lượt dev 16/12 theo định nghĩa đoạn (bản theo trang cũ giữ ở `summary_pagerank.json`): Hit@5 không đổi; MRR@10 dense 0,776 → **0,778** (36 câu), 0,764 → **0,771** (14 câu đã xác minh); hybrid không đổi. Chênh lệch hybrid − dense theo cặp (CI 95%): 36 câu Hit@5 +0,0278 [−0,0556; 0,1389], MRR@10 +0,0500 [−0,0333; 0,1315]; 14 câu đã xác minh Hit@5 +0,0714 [0; 0,2143], MRR@10 −0,0310 [−0,1429; 0,0500]. Mọi khoảng đều chứa 0 → trên dev chưa có khác biệt rõ giữa hai cấu hình.

## Kiểm thử đầu-cuối (T26)

Chạy ngoài sandbox từ gốc worktree bằng PowerShell: `./scripts/e2e.ps1`.
Yêu cầu Docker Desktop, uv, Node/npm, Python 3.11, Edge đã cài và cache E5 thật
`intfloat/multilingual-e5-small` tại `D:/hf-cache`. Không chạy `playwright install`.
Script chạy `npm ci` để khôi phục cả install scripts bị sandbox chặn trước đó.

Script dùng Compose project `dut_e2e`, DB `127.0.0.1:5438/dutlearn` và chỉ xóa/tạo
lại schema `public` của DB này, migrate rồi chạy `python -m app.seed`. Nếu biến
`DUT_DATABASE_URL` hiện có trỏ nơi khác (kể cả dev 5433), script từ chối **trước**
khi chạy Docker/SQL; bỏ biến đó ở terminal E2E riêng rồi chạy lại. Các cổng 5438,
8100, 11500, 5180 phải rảnh. Guard SQL kiểm lại host, port, database, query và
project trước khi DROP. Không xóa volume hay dữ liệu dev. Kết thúc script dừng DB
E2E; Playwright quản lý vòng đời fake LLM/API/web. Giao diện được build vào
`apps/web/dist-e2e` rồi phục vụ bằng `vite preview` (RV37), nên sửa mã nguồn trong lúc
chạy không làm trang tự tải lại và hủy request giữa kịch bản. Biến môi trường được phục hồi.
Học liệu lưu tại thư mục tạm `dut-e2e-<UUID>` riêng mỗi lượt, giữ lại để điều tra.

Tài khoản seed: `gv1@dutlearn.local`, `sv1@dutlearn.local` ở KTLT-01;
`gv2@dutlearn.local` dùng lấy ID KTLT-02 để kiểm quyền. Mật khẩu chỉ cho DB giả
`e2e-only-password`. Mỗi spec tạo học liệu/bài tập/câu hỏi tên riêng theo project,
thời điểm và test ID, không phụ thuộc spec trước. Hai viewport là 1280×800 và
360×740; một worker, không retry; tất cả locator theo role/nhãn. Fixture kiểm
console/pageerror và chiều rộng trang; chỉ cho phép HTTP 404/410 ở ca thu hồi/quyền,
503/504 ở ca cố tình gây lỗi mô hình, 401 của `auth/me` khi khách mở trang chủ (spec 10). Không giả lập API ứng dụng hoặc embedding.
Teardown đăng nhập API bằng tài khoản seed GV và thu hồi đúng các phiên bản do
test vừa tạo, tránh các bản fixture giống nhau tích lũy vượt cửa sổ 20 ứng viên
truy xuất dense. Bài tập, câu luyện tập và lịch sử vẫn giữ trong DB E2E để điều tra.
DevDependency `@types/node` bổ sung cho `process.env` trong cấu hình và mã E2E;
đây là khai báo kiểu cần cho typecheck, không thêm dependency runtime ứng dụng.

Spec `10-a11y` (RV53) chạy axe-core (`@axe-core/playwright`, devDependency) với luật WCAG 2.1 A/AA trên trang chủ,
đăng nhập, các trang SV (lớp, bài tập, luyện tập, tiến độ, đọc tài liệu), GV (gồm hộp AI đề xuất câu hỏi và menu
người dùng đang mở) và quản trị, ở cả hai viewport; mọi vi phạm làm test hỏng. Đây là kiểm tra tự động theo luật,
không thay cho thử với trình đọc màn hình hay người dùng thật.

LLM chuẩn thư viện Python tại `e2e/fake_llm.py` chỉ bind `127.0.0.1:11500`,
có `/v1/models`, `/v1/chat/completions` và `/__control` nhận mode `ok/down/slow`.
Mode slow chờ 7 giây, API timeout 5 giây. Câu trả lời dùng `[1]` ngoài code theo
parser tutor; hint không có khối mã; practice dùng các khóa JSON tiếng Việt theo
`practice-v2`. Đây là kiểm thử tích hợp với LLM giả, không đánh giá chất lượng Qwen.

**Hiệu chỉnh ngưỡng E2E:** `e2e/calibrate.py` dùng đúng `extract_text`,
`chunk_document` và E5 thật của ingest, đo cosine lớn nhất của từng câu trong
`e2e/fixtures/questions.json` với các chunk của fixture tự viết `con-tro.md`.
Ngưỡng = trung điểm cosine câu có đáp án và câu nấu ăn; dừng nếu không tách được.
Script đặt `DUT_RETRIEVER=dense`, `DUT_MIN_SCORE_DENSE` (tên cấu hình thực tế,
không có `DUT_MIN_SCORE` chung) và `DUT_MIN_SCORE_HYBRID` bằng giá trị này.
Không đổi ngưỡng chính thức. `HF_HUB_OFFLINE=1` bảo đảm dùng cache đã có.

| Số đo E5 cho fixture T26 | Giá trị |
| --- | --- |
| Cosine câu có đáp án | 0,9175 |
| Cosine câu ngoài học liệu | 0,7823 |
| Ngưỡng E2E | 0,8499 (chỉ cho môi trường E2E) |

Mỗi lần chạy, số đo chính xác được in ở terminal và ghi
`apps/web/test-results/calibration.json` (giữ ngoài `test-results/browser` để
Playwright không dọn mất). Số trong bảng đo ngày 16/12/2026. Trace/screenshot lỗi ở `test-results/browser`, HTML ở `playwright-report`;
cả hai được gitignore.

**Chẩn đoán khi E2E lỗi (RV21).** API E2E ghi log (dòng truy cập, lỗi kèm `request_id`,
log ứng dụng) vào `apps/web/test-results/api.log` qua `apps/web/e2e/api-log.json`;
terminal chỉ còn cảnh báo trở lên. Mỗi phản hồi có header `X-Request-ID`, trace
Playwright ghi lại header này nên đối chiếu được với `api.log`. Khi lượt chạy lỗi,
`e2e.ps1` chép `api.log`, `test-results/browser` và `playwright-report` vào
`apps/web/test-results/runs/<thời điểm>/` (lượt sau không ghi đè), chỉ khi các file
đó do chính lượt này ghi; lỗi trước khi API chạy (ví dụ cổng bận) thì không chép gì.
Bước dừng DB E2E cuối script chờ tối đa 90 giây: Docker Desktop treo ở bước này
(xem RV15–RV18) thì script in cảnh báo và thoát theo kết quả test, không treo theo.

**Khác biệt hành vi đã đọc từ code:** câu GV soạn công bố trực tiếp, không có nút
Duyệt; bước duyệt dành cho câu AI. Spec kiểm quy tắc này và câu AI nháp có link
nguồn nhưng không hiện với SV.

**Thu hồi khi đang hỏi (`04-revoke.e2e.ts`).** Mở trích dẫn cũ trả 410 và giao diện
báo nguồn đã thu hồi; lịch sử ẩn danh sách nguồn. Hỏi lại **trong ngữ cảnh học liệu
vừa thu hồi** trả 404 — đúng I1 (học liệu không còn đọc được thì không lộ, không trả
lời trong ngữ cảnh đó). Trước đây giao diện chỉ báo "Không thể gửi câu hỏi"; nay
`TutorPanel` báo rõ học liệu hoặc lớp không còn hiệu lực và gợi ý quay lại trang lớp
(sửa khi nghiệm thu T26, có unit test).

Kiểm tra tĩnh: `npm run lint`, `npm run typecheck`, `npm test`,
`python -m py_compile e2e/fake_llm.py`, `python e2e/smoke_fake_llm.py`,
`npx playwright test --list` trong `apps/web`. Lệnh list phải thấy 18 test/9 file.
**Nghiệm thu 16/12/2026:** `./scripts/e2e.ps1` đạt **18/18 hai lượt liên tiếp**
(mỗi lượt ~2 phút, Edge, 1280×800 và 360×740), không còn expected failure; DB dev
5433 không bị đụng. Vitest 305/305, build đạt.

## Bằng chứng nghiệm thu T25 (16/12/2026)

- `uv run pytest` trên PostgreSQL: 799 passed, 3 skipped. ruff, format, mypy: đạt. Trong đó `test_backup.py`: 23 passed, 1 skipped (ca dump thật cần `pg_dump` trên PATH; đã thay bằng diễn tập thật bên dưới).
- Sao lưu thật DB dev (`dut_main`, qua `docker exec`): 2,4 s; `db.dump` 4,99 MB, `materials.zip` 1,20 MB. Manifest có revision `0007_chat_message_asker_role` và số dòng 13 bảng, không chứa URL hay mật khẩu. `verify` đạt.
- Khôi phục vào DB trống `dut_restore` (cổng 5437): 3,0 s. Số dòng khớp, ví dụ users 15, chunks 2322, chat_messages 268, learning_events 52. Ba cảnh báo thiếu file là các phiên bản đã thu hồi hoặc bị thay mà dữ liệu dev gốc vốn không còn file (đúng thiết kế: chỉ cảnh báo). Chạy API trên bản khôi phục: đăng nhập được; `GET /material-versions/{id}/file` trả PDF có sha256 trùng file gốc.
- Khôi phục đè DB đang chạy mà không có `--force`: bị từ chối (exit 1).
- `--profile full up -d --build` trên project riêng (cổng DB 5439, API 8120, web 8090): build 16 phút lần đầu. Ba dịch vụ healthy; web 200; `/api` qua nginx hoạt động. Lần hỏi đầu tải E5 vào volume `hf_cache` (58 s), các lần sau dùng cache. Container gọi được Ollama native qua `host.docker.internal` (`llm: true`), trong khi Ollama vẫn chỉ nghe ở 127.0.0.1. `docker restart` API: healthy lại sau khoảng 9 s.
- Image API không chứa `.env`, `tests/`, `/data` hay trọng số model. Image web chỉ chứa file tĩnh.
- Hạn chế lúc nghiệm thu: image API 9,4 GB vì torch kèm CUDA (embedding chỉ cần CPU). Đã xử lý ở RV2 bên dưới.

## Bằng chứng nghiệm thu RV1b (16/12/2026)

Sửa sau review sâu phía máy chủ (hợp đồng v0.6). Chạy ngoài sandbox trên PostgreSQL 16 thật:

- `uv run pytest` toàn bộ (DB test riêng): 903 ca; 4 ca `test_lecturer_history_hidden_after_demotion` lộ lỗi `recheck_admin` gọi `db.refresh()` trên đối tượng người dùng thuộc session khác → sửa để kiểm hàng `users` vừa đọc dưới khóa chia sẻ; chạy lại `test_tutor.py`, `test_rv1_races.py`, `test_admin_crud.py`: 174 đạt.
- `tests/test_rv1_races.py` (hai session, barrier, `lock_timeout`) chạy lặp 5 lần: 65/65 đạt mỗi lần, không treo, không deadlock.
- E-S: `uv run python ../../evals/safety/run_es.py` → **45/45 đạt** (thêm ES-E05, ES-F04, ES-C06); `test_run_es.py` 35 đạt.
- Migration `0008_chat_message_sources`: `upgrade head` → `downgrade -1` (về 0007) → `upgrade head`; cột `source_version_ids uuid[] NOT NULL DEFAULT '{}'`.
- `ruff check`, `ruff format --check` (116 tệp), `mypy app` (75 tệp): đạt.

## Bằng chứng nghiệm thu RV1f (16/12/2026)

Sửa sau review sâu phía web/vận hành. Chạy ngoài sandbox:

- Web: `npm run lint`, `npm run typecheck`, `npm run build` đạt; Vitest **312/312** (chạy lặp 3 lần). Ca `đăng xuất xóa cache` từng chập chờn khi máy tải nặng (mock vẫn trả người dùng cho `/auth/me` sau đăng xuất) → mock trả 401 sau logout như máy chủ thật.
- Backend: `uv run pytest` toàn bộ trên PostgreSQL thật: 812 đạt, 3 bỏ qua.
- F1 Space: `build_space.ps1` vào thư mục tạm chỉ chép 2 học liệu (bản active đã công bố, `visibility=students`, lớp open, có giấy phép CC BY 3.0) — khớp truy vấn DB dev; bản không active không bị chép. Bổ sung loại `e2e/`, `playwright-report/`, `test-results/`, `__pycache__`, `*.test.ts(x)`, `playwright.config.ts` và script test khỏi thư mục Space; `npm run build` trong thư mục Space đạt. Đích trong repo và thư mục không rỗng thiếu dấu `.dutlearn-space` bị từ chối (exit 1, không xóa gì); `test_build_space.ps1`: 9 ca đạt.
- F2 restore: container sai mà không có DB cùng tên → từ chối; container sai có DB cùng tên `dutlearn` cùng `--force` → từ chối "DB trong container không trùng instance và database của URL đích", hai DB không đổi; container đúng → khôi phục đạt (15 người dùng, revision 0007).
- E2E: thêm bước chờ DB nhận 3 truy vấn TCP liên tiếp (volume mới có thể báo healthy trong lúc initdb rồi khởi động lại). Ca F15 (thu hồi khi LLM đang giữ kết quả) lộ lỗi thật trên mã hiện tại: `ask` chèn `chat_sessions` trước khi gọi LLM nên khóa khóa ngoại chặn thu hồi đến khi hết thời gian chờ; RV1b dời bước chèn ra sau sinh câu trả lời — nghiệm thu E2E đầy đủ thực hiện sau khi gộp RV1b.
- Lần chạy E2E lặp trên nhánh tích hợp lộ lỗi giao diện thật: học liệu vừa tải lên không xuất hiện nếu yêu cầu tải danh sách đầu tiên của trang còn đang chạy (TanStack Query không hủy lần tải đầu khi invalidate mà gộp vào nó, nhận danh sách đọc trước khi ghi; vì không còn bản "đang xử lý" nên không thăm dò lại). Sửa bằng `AppQueryClient` (hủy truy vấn đang chạy trước mỗi invalidate) dùng cho toàn ứng dụng; test hồi quy `src/api/queryClient.test.ts` tái hiện lỗi với `QueryClient` gốc.

### Nghiệm thu tích hợp RV1b + RV1f (16/12/2026)

Nhánh gộp hai bản sửa: `uv run pytest` **916 đạt, 3 bỏ qua**; Vitest **314/314**; lint, typecheck, build đạt; E2E **20/20 ba lượt liên tiếp** (10 kịch bản × 2 viewport, gồm ca thu hồi khi LLM đang giữ kết quả → 409 `source_changed`, không lưu câu trả lời). Trước khi sửa `AppQueryClient`, 2/3 lượt lặp có một ca mobile treo 2 phút ở bước chờ nút "Công bố".

## Image API chỉ dùng CPU (RV2, 16/12/2026)

`uv.lock` giải torch bản CUDA trên Linux. `services/api/Dockerfile` xuất danh sách gói từ lock, cài wheel CPU của đúng phiên bản torch đó từ `download.pytorch.org/whl/cpu`, rồi cài các gói còn lại đúng phiên bản trong lock, không kèm gói phụ thuộc phát sinh (giống `deploy/hf-space/Dockerfile`). Lock và môi trường native không đổi.

Bằng chứng (project riêng `dut_rv2`, cổng DB 5441, API 8141, web 8181; đã `down -v`):

- Image API 1,89 GB (trước đó 9,4 GB); build 47 s khi đã có cache tầng nền. `torch 2.15.0+cpu`, `cuda.is_available() = False`; `uv pip check` đạt. Danh sách gói trong image trùng lock, trừ `colorama` và `tzdata` (chỉ dành cho Windows).
- `--profile full up -d --build --wait`: ba dịch vụ healthy. E5 chạy CPU trong container (vector 384 chiều; lần đầu 55 s gồm tải model).
- Luồng thật qua nginx với Ollama native: giảng viên tải PDF tự soạn → xử lý `ready` sau 20 s → công bố; sinh viên hỏi → 200, câu trả lời có trích dẫn [1] đúng trang và mở được. Thu hồi → hỏi lại bị từ chối vì thiếu căn cứ, mở trích dẫn cũ trả 410.
- Lưu ý: profile `full` gắn `../data` của repo vào `/data`, nên file tải lên khi thử sẽ nằm trong `data/` của máy dev. Đã xóa file thử sau khi kiểm.


## Nghiệm thu RV3o (16/12/2026)

- Image API và image Space cài torch CPU theo `services/api/docker/torch-cpu.txt` (đúng phiên bản trong lock, kèm sha256 của wheel x86_64 và aarch64), các gói khác cài với hash trong lock (`--require-hashes --no-deps`), sau đó `uv pip check`. Khi nâng torch trong `uv.lock` phải sửa file này; build dừng nếu hai phiên bản khác nhau.
- Kiểm thật (project `dut_rv3o`, đã `down -v`): build đạt, image 1,89 GB, ba dịch vụ healthy, `torch 2.15.0+cpu`. Sửa một ký tự hash → uv từ chối cài vì hash không khớp; phiên bản ghim khác lock → bước kiểm phiên bản thất bại.
- Nginx: `/api/classes/*/practice/generate` chờ 5 × (timeout + hàng đợi) + 30 s = 631 s mặc định; các API khác 151 s (đọc từ `default.conf` trong container).
- `AppQueryClient` chỉ hủy các query sắp được refetch, và không hủy khi `refetchType: 'none'` hoặc `cancelRefetch: false`. Có 3 test mới; cả 3 thất bại với bản cũ.

## Nghiệm thu RV3b + RV3f (16/12/2026)

Đợt sửa sau khi Codex review lại RV1 và RV2 (chỉ đọc). Brief: `docs/engineering/tasks/RV3b.md`, `RV3f.md`. Không hoãn mục nào. Một ý không sửa: `--force` của khôi phục vẫn cho phép ghi đè DB đang chạy, vì đó là chủ đích đã ghi ở trên.

- **RV3b (máy chủ):** tạo, sửa, xóa câu luyện tập và `/reprocess` nay khóa theo đúng thứ tự §5.1 rồi kiểm lại vai trò sau khi chờ khóa. Bộ lọc gợi ý chặn hàm C với mọi thứ tự từ khóa khai báo, kể cả `int* f(...)` viết liền. Codex bỏ sót ca này; Tech Lead phát hiện khi thử ca biên và đã sửa.
- **RV3f (web/vận hành):** đổi trang khi đang xem nguồn vẫn giữ phiên trợ giảng gốc và đích "Quay lại". `build_space.ps1` kiểm mọi cây nguồn trước khi chép; gặp junction hoặc symlink thì từ chối, và robocopy có thêm `/XJ`.
- **Kiểm thật trên nhánh tích hợp `int/RV3` (= RV3b + RV3f + RV3o):**
  - pytest trên PostgreSQL: 944 passed, 3 skipped. ruff và mypy đạt.
  - `test_rv1_races.py` đạt 80/80 trong 7 lượt liên tiếp. 15 test đồng thời mới đều thất bại trên mã cũ.
  - E-S 45/45.
  - Vitest 319/319; lint, typecheck và build đạt. 3 test Reader mới và 3 test `AppQueryClient` mới đều thất bại trên mã cũ.
  - `test_build_space.ps1`: 9 ca cũ đạt. Junction trong nguồn bị từ chối, đích rỗng và đích đã có dữ liệu đều giữ nguyên. Ca file symlink bị bỏ qua vì cần quyền Administrator.
  - E2E 20/20, ba lượt liên tiếp.

## Nghiệm thu T29 — cài lại từ đầu (16/12/2026)

Clone sạch từ GitHub (commit `8b456e1`) vào thư mục mới, project Compose riêng (`dut_clean`, DB cổng 5444), làm đúng theo README và `DEMO_LOCAL.md`.

- `uv sync --frozen` 5,5 s; migration và seed đạt; `npm ci` khoảng 10 s.
- `check.ps1` với `DUT_TEST_DATABASE_URL`: pytest 944 passed. Vitest lộ một test chập chờn có từ T06e (`Reader.pdf.test.tsx`, 2/10 lượt hỏng): test kiểm chế độ văn bản trước khi effect chạy xong. Đã sửa bằng `waitFor`; sau đó 20/20 lượt đạt ở cả repo chính và bản clone.
- `demo_seed --pdf` với giáo trình VOER mất khoảng 68 s: 6 tài khoản, 3 bài học, 1 học liệu, 3 bài tập, 6 câu luyện tập. Health báo db và llm đều sẵn sàng.
- `demo-warmup.ps1` (mặc định đăng nhập tài khoản demo khi có `DUT_DEMO_PASSWORD`): câu trả lời có 1 trích dẫn sau 20,3 s.
- Trình duyệt 1280 px, vai sinh viên: đăng nhập → lớp → đọc học liệu → hỏi "Con trỏ trong C dùng để làm gì?" → câu trả lời trích trang 133 và 150 → mở nguồn đúng trang 133, có tô sáng.
- Thiếu sót tài liệu đã sửa trong README: pytest chỉ đọc `DUT_TEST_DATABASE_URL` từ môi trường; cần trỏ tới `DEMO_LOCAL.md` và nguồn PDF (kèm SHA-256); lưu ý trùng project/cổng; phím gửi câu hỏi là Ctrl+Enter.
- Vận hành (sửa sau đợt rà soát RV4): `deploy_cloud_run.ps1` đặt `DUT_LLM_TIMEOUT_S`/`DUT_LLM_QUEUE_WAIT_S` và `--timeout` = 5 × (timeout + hàng đợi) + 31 s (631 s mặc định; vượt 3600 s thì dừng). `build_space.ps1` loại thêm `services/api/data`, `models`, `.cache`, các file trọng số (`*.safetensors`, `*.bin`, `*.pt`, `*.pth`) và ghi `.dockerignore` ở gốc Space. Đã thử bằng cách cài sẵn file giả `models/fake.bin` và `data/leak.txt`: cả hai không bị chép.

## Nghiệm thu RV4b (16–17/12/2026)

Sửa sau đợt rà soát quyền và khóa (9 ý xác nhận, 2 ý có thể xảy ra). Brief: `docs/engineering/tasks/RV4b.md`.

- Bài tập (tạo/sửa/xóa) và bài học (sửa/xóa) khóa lớp rồi kiểm lại vai trò sau khi chờ khóa (§5.1). Bài học đã bị xóa trong lúc chờ khóa trả 404.
- Thứ tự khóa bài học: Codex review phát hiện bài học khóa `FOR UPDATE` rồi chờ lớp sẽ deadlock với thao tác tạo câu luyện tập (đang giữ lớp, kiểm tra khóa ngoại lấy `FOR KEY SHARE` trên bài học). Đã tái hiện được (40P01). Sửa: bài học khóa `FOR NO KEY UPDATE`; mọi thao tác chèn tham chiếu bài học khóa lớp trước. Quy tắc ghi trong hợp đồng §5.1. Test cho cả hai chiều đều thất bại với `DeadlockDetected` trên mã cũ và đạt sau khi sửa. Codex review lại: không còn phát hiện.
- Sự kiện học tập khóa lớp `KEY SHARE` trước hàng người dùng, nên không deadlock với admin đóng lớp.
- Câu hỏi dài: embedding truy vấn bị cắt ở 512 token thay vì lỗi; đoạn học liệu vẫn kiểm chặt. Kiểm với E5 thật: câu 2000 ký tự (1205 token) cho vector 384 chiều; đoạn cùng độ dài bị từ chối.
- Văn bản trang của phiên bản xử lý lỗi hoặc không đọc được trả 409 `invalid_state`. Ký tự NUL ở trường đăng nhập và `DataError` của DB trả 422 `validation_error`.
- Kiểm thật trên `int/RV4` (= RV4b + T29): pytest 1001 passed, 3 skipped; ruff và mypy đạt; test đồng thời (`test_rv1_races`, `test_rv4_races`, bài học, bài tập, luyện tập) đạt 288/288 trong 5 lượt; E-S 45/45; Vitest 319/319; lint, typecheck và build đạt.
- E2E 20/20 trong 3 lượt. Hai lượt đầu, test đều đạt nhưng Docker Desktop treo khi dừng container `dut_e2e-db-1` (log VM báo lỗi unmount sau lần khởi động lại trước đó). Đã khởi động lại Docker, xóa container và volume E2E (dữ liệu dùng một lần), lượt thứ ba chạy và dừng sạch.

## Nghiệm thu RV5 (17/12/2026)

Đợt sửa sau rà soát bổ sung (Codex chỉ đọc, các vùng RV4 chưa đọc). Brief: `docs/engineering/tasks/RV5.md`; hai ý ghi giới hạn, không sửa (lý do trong brief).

- Thứ tự cột PDF (XY cut) dùng ngăn xếp tường minh, không còn đệ quy theo khối. Trước đây trang có vài nghìn khối làm xử lý lỗi `RecursionError`. Thứ tự kết quả giữ nguyên: 20.000 ca ngẫu nhiên trùng với bản cũ; giáo trình VOER 201 trang trích xuất giống hệt (cùng mã băm).
- Lỗi tải/chạy mô hình embedding khi hỏi trả 503 `embedding_unavailable` (thông báo tiếng Việt, có thử lại trên giao diện) thay vì 500; không lưu phiên/tin nhắn rác. Đoạn học liệu quá 512 token vẫn báo lỗi khi xử lý như cũ.
- Cache danh sách học liệu tách theo vai trò trong lớp; khi tải lại lỗi thì không hiện danh sách cũ. 5 test web mới đều thất bại trên mã cũ.
- Model SQLAlchemy khai báo đủ CHECK/partial UNIQUE/index như migration. Test parity so CSDL sau migration với metadata (Alembic `compare_metadata` + tên CHECK); test này bắt thêm một UNIQUE thừa trên `reading_positions` (trùng khóa chính), đã bỏ khỏi model.
- Kiểm thật: pytest 1019 passed, 3 skipped; ruff, mypy đạt; E-S 45/45; Vitest 324/324; lint, typecheck, build đạt; E2E 20/20 trong 3 lượt liên tiếp. Codex review lại: một ý (XY cut vẫn đệ quy theo phép cắt) — đã sửa, có test 3.000 khối.
- Kiểm với mô hình thật sau RV4/RV5 (17/12, DB demo dùng một lần, đã `down -v`): `demo_seed --pdf` với giáo trình VOER; trình duyệt 1280 px, vai sinh viên. Qwen2.5-7B trả lời "Hàm đệ quy trong C cần điều kiện dừng để làm gì?" có trích dẫn trang 112, mở nguồn đúng trang có tô sáng. Câu hỏi 1.990 ký tự toàn mã C trả 200, không lỗi console. Lần này lộ lỗi in tiếng Việt khi chuyển hướng đầu ra của `demo_seed` trên Windows; đã sửa ở T29b.

## Nghiệm thu RV6 — gia cố bảo mật (17/12/2026)

Sau rà soát bảo mật (Codex chỉ đọc). Brief: `docs/engineering/tasks/RV6.md`.

- Upload: middleware kiểm phiên đăng nhập và kích thước **trước** khi đọc body multipart (401/413). Codex review lại phát hiện hai đường vượt (ID không phải UUID, tiền tố `root_path` sau proxy); đã sửa: middleware khớp theo đường dẫn router thấy và chặn mọi dạng ID. Test cho từng đường vượt thất bại trên bản đầu.
- Đăng nhập: giới hạn số phép kiểm mật khẩu Argon2 chạy đồng thời (mặc định 2, chờ tối đa 5 s), quá tải trả 429 có `Retry-After` và không cộng lần sai. Không có giới hạn theo IP (ghi giới hạn trong hợp đồng).
- Mật khẩu mới tối thiểu 10 ký tự (tạo, đặt lại, đổi); form web chặn trước khi gửi. Đổi mật khẩu cấp lại mã phiên hiện tại, cookie mới; mã cũ hết hiệu lực.
- Demo seed cần ba mật khẩu khác nhau cho quản trị, giảng viên, sinh viên (`DEMO_LOCAL.md`).
- Header `nosniff`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`, CSP `frame-ancestors 'none'; base-uri 'self'; object-src 'none'` trên nginx và `serve.py` (kể cả 404).
- Kiểm thật: pytest 1067 passed, 3 skipped; ruff, mypy đạt; Vitest 330/330, lint, typecheck, build đạt; E2E 20/20 trong 3 lượt, thêm 1 lượt sau khi sửa middleware. Compose `--profile full` thật: header có trên `/`, `/api/health`, 404, 403; upload 3 MB không đăng nhập qua nginx trả 401 với cả ID hợp lệ và ID sai. Các test chỉ chạy được với DB đều thất bại trên mã cũ.

## Nghiệm thu RV7 — truy cập và trải nghiệm web (17/12/2026)

Sau rà soát giao diện (Codex chỉ đọc). Brief: `docs/engineering/tasks/RV7.md`. Mục D (chuyển focus sau điều hướng SPA) ghi giới hạn, không sửa.

- Đăng nhập: 429 `auth_busy` (RV6) hiện "Hệ thống đang bận…" và chỉ khóa nút theo `Retry-After` (mặc định 5 s), không còn bị hiểu là khóa 15 phút. 429 không rõ mã hiện thông báo chung và không khóa form.
- Trình đọc: lỗi tải trang chỉ hiện trong khung tài liệu; trợ giảng và câu hỏi đang soạn được giữ. Lỗi quyền/thu hồi (403/404/410) từ văn bản hoặc PDF vẫn chặn toàn trang (Codex review lại chỉ ra thứ tự ưu tiên; đã sửa, có test bảo vệ — trong jsdom không tái hiện được lỗi trên bản trước).
- Dialog AI đề xuất câu: đóng bằng Esc vẫn giữ trạng thái chờ/lỗi/0 câu ngoài dialog. Bộ đếm chờ của trợ giảng ra khỏi live region. Đổi mật khẩu: lỗi nối `aria-describedby`, focus trường sai. Luyện tập: lỗi `source_changed`/`invalid_transition` làm mới danh sách. Phương án có khối mã dài không tràn ngang.
- Kiểm thật: Vitest 345/345 (14 test mới thất bại trên mã cũ); lint, typecheck, build đạt; E2E 20/20 trong 3 lượt, thêm 1 lượt sau sửa review.

## Nghiệm thu RV8 — trợ giảng và thực nghiệm EX01 (17/12/2026)

Sau rà soát chỉ đọc pipeline trợ giảng, sinh câu hỏi, script thực nghiệm và số liệu tiến độ. Brief: `docs/engineering/tasks/RV8.md`.

- Trợ giảng: cổng đủ căn cứ được kiểm lại trên các đoạn thực sự còn trong prompt sau khi cắt theo ngân sách ngữ cảnh (với hybrid, thứ hạng RRF không theo cosine). Không còn đoạn đạt ngưỡng → `insufficient_evidence`, không gọi LLM.
- Câu trả lời rỗng hoặc toàn khoảng trắng từ LLM → 503 `llm_unavailable`, tin nhắn lưu `status=error`. Kiểm ở dịch vụ trợ giảng, không ở parser chung (Codex review chỉ ra lời gọi làm nóng `max_tokens=1` có thể trả rỗng hợp lệ).
- `evals/ex01/benchmark.py`: lượt stream lỗi/thiếu `done` được đánh dấu `ok=false` và loại khỏi thống kê (kèm mẫu số); VRAM lấy mẫu nền mỗi 0,2 s, gọi là "lớn nhất quan sát". Đo lại trên RTX 3060: 12/12 lượt thành công, câu trả lời giống hệt run 01/11; xem `evals/ex01/REPORT.md`.
- Kiểm thật: pytest 1073 passed, 3 skipped; test EX01 6 passed; ruff, mypy đạt; E-S 45/45; E2E 20/20 trong 3 lượt. 11 test mới thất bại trên mã cũ (ca đối chứng của cổng căn cứ đạt trên cả hai bản, như dự kiến).

## Nghiệm thu RV9 — tài liệu khớp mã (17/12/2026)

Rà soát đối chiếu tài liệu – mã (Codex chỉ đọc): 9 sai lệch, đã sửa trong tài liệu và lời nhắc của `demo-warmup.ps1` (brief `docs/engineering/tasks/RV9.md`). Điểm cần nhớ khi demo: giữ mô hình trong GPU bằng `DUT_LLM_KEEP_ALIVE` của API, không phải `OLLAMA_KEEP_ALIVE`. Kiểm tra: tự chạy lại bộ lọc gợi ý với `x = 1;`/`x++;` (không đổi); script PowerShell parse được.

## Nghiệm thu RV10 — sao lưu/khôi phục và seed (17/12/2026)

Sau rà soát vận hành (Codex chỉ đọc). Brief: `docs/engineering/tasks/RV10.md`; giới hạn còn lại ghi ở cuối hợp đồng.

- Backup lấy danh sách học liệu từ **cùng snapshot** với bản dump; nén đúng các tệp DB tham chiếu, mỗi tệp phải có và khớp `checksum_sha256`, nếu không backup thất bại. Tệp mồ côi/tệp tạm không vào ZIP (`unreferenced_files` trong manifest). Manifest `format: 2` có danh sách học liệu; `verify` đối chiếu từng tệp trong ZIP; bản `format: 1` cũ vẫn đọc được.
- Restore từ chối ZIP có tệp trùng tên thư mục trước khi chạm DB; sau khôi phục, tệp thiếu/sai mã băm làm lệnh thất bại (trước đây chỉ cảnh báo).
- Wrapper PowerShell nhận đường dẫn tương đối. Seed chạy lại không công bố bản chấm nháp giảng viên thêm sau seed.
- Test round-trip với `pg_dump`/`pg_restore` thật: đặt `DUT_TEST_PG_CONTAINER=dut_main-db-1` khi máy không có công cụ PostgreSQL trên PATH.
- Kiểm thật: pytest 1083 passed, 2 skipped; ruff, mypy đạt; E2E 20/20; Codex review lại không có phát hiện; test mới thất bại trên mã cũ; round-trip thật qua container đạt; chạy tay `backup.ps1 create/verify` và `restore.ps1` với đường dẫn tương đối từ ngoài repo trên DB demo tạm (2 tệp học liệu khôi phục đúng mã băm), rồi xóa DB/thư mục tạm.

## Nghiệm thu RV11 — bài tập, chấm điểm và cache giao diện (17/12/2026)

Sau rà soát logic giao diện (Codex chỉ đọc). Brief: `docs/engineering/tasks/RV11.md`; giới hạn ghi cuối hợp đồng.

- Form chấm: chưa sửa thì tự cập nhật theo bản chấm mới nhất; đã sửa mà bản nháp đổi ở nơi khác thì cảnh báo và có nút "Dùng bản mới nhất" (trước đây lưu nháp âm thầm ghi đè).
- Không mất nội dung chưa lưu: hỏi trước khi đổi sinh viên/phiên bản khi đang chấm dở, hỏi trước khi đóng hộp sửa bài tập có thay đổi; bài đang soạn của sinh viên giữ trong `sessionStorage` (xóa khi nộp thành công hoặc đăng xuất); trình duyệt cảnh báo khi tải lại/đóng tab lúc còn thay đổi.
- Cache bài tập theo vai trò lớp; đổi vai trò xóa cache vai trò cũ; giao diện sinh viên không hiện bài nháp. Nộp bài, làm luyện tập, công bố điểm làm mới tiến độ.
- Codex review lại chỉ ra 3 lỗi trong bản đầu (bấm lại cùng sinh viên làm mất bảo vệ, mốc so sánh sau khi lưu, khôi phục bài nháp mất khóa idempotency — nay lưu cả nội dung và khóa); đã sửa, có test.
- Kiểm thật: lint, typecheck, build đạt; Vitest 356/356 (các test mới thất bại trên mã cũ, trừ test lưu đang chờ — TanStack v5 giữ options lúc `mutate` nên bản cũ cũng đúng ở ca này; giữ làm test hồi quy). E2E 7 lượt: 6 lượt 20/20; 1 lượt hỏng `08-model-error` (desktop, chờ phản hồi `/api/tutor/ask` quá 120 s dù máy chủ đã ghi `llm_timeout` sau 5 s) — vùng RV11 không chạm, không tái hiện ở 6 lượt còn lại, chưa rõ nguyên nhân (artefact bị lượt sau ghi đè). Theo dõi.


## Nghiệm thu RV15–RV18 (17/12/2026)

Sau ba đợt rà soát chỉ đọc của Codex (nhập học liệu và luyện tập; quản trị và lớp học; độ phủ test quyền theo từng endpoint).

- RV15: khi cache BM25 trống, chỉ đọc các cột văn bản và siêu dữ liệu của đoạn, không tải vector; SQL biên dịch giữ nguyên FROM/JOIN/WHERE/ORDER BY. Lớp 1.911 đoạn trên DB dev: 250–450 ms → khoảng 25 ms.
- RV16: lọc số trang `n/m` chỉ trong dải 10 % đầu/cuối trang theo hướng hiển thị (có tính trang xoay); dòng khai báo hàm lặp ở đầu một phần khối mã chỉ bị bỏ khi chính nó làm dòng kế tiếp (vốn vừa ngân sách) vượt 480 token, thay vì làm version `failed` (dòng tự nó quá dài vẫn `failed`); câu AI nháp lấy bài học từ học liệu đã khóa. Văn bản trang trích từ giáo trình 201 trang giống hệt từng byte trước/sau (đo bằng script so sánh, không lưu trong repo). Hợp đồng v0.9 ghi hai giới hạn: thụt lề mã PDF, và phải nhập lại PDF nếu đổi `DUT_SPACE_GAP_RATIO`.
- RV17: chi tiết lớp trả 404 thay vì 500 khi lần đọc lại thấy mất thành viên hoặc là sinh viên của lớp đã đóng; mỗi lần chạy, seed demo công bố lại hai bài học mẫu đầu nếu đang là nháp; trang danh sách lớp lấy `/classes` làm chuẩn và làm mới `/auth/me` khi `/classes` có cặp lớp–vai trò mà `/auth/me` chưa có (không phát hiện trường hợp bị gỡ khỏi lớp).
- RV18 (chỉ test): schema OpenAPI có 67 thao tác; khi gửi kèm header CSRF, cả 65 thao tác có bảo vệ (trừ `/api/health` và đăng nhập) trả 401 nếu chưa đăng nhập (thiếu CSRF thì thao tác ghi bị chặn 403 trước). Sinh viên lớp đóng nhận 404 ở 19 thao tác giảng viên được kiểm về bài học, học liệu, câu luyện tập và tiến độ (đối chứng lớp mở: 403; bài tập/chấm điểm đã có test lớp đóng riêng); văn bản trang bản đã thu hồi; các nhánh của `POST /events`.
- Kiểm thật trên `main` `5adca42`: `check.ps1` đạt (pytest 1211 passed, 2 skipped; `evals/` 55; Vitest 369; lint, typecheck, build). E2E 20/20 trên RV16 và RV17. Test mới thất bại trên mã cũ (RV15–RV17); RV18 thử đột biến điều kiện kiểm lớp và kiểm vai trò của sự kiện thì test hỏng.

**Docker Desktop treo khi dọn E2E.** Hai lượt E2E liên tiếp đạt 20/20 nhưng `docker compose stop db` của project `dut_e2e` treo, kéo theo mọi lệnh `docker` (container đang chạy vẫn phục vụ cổng 5433). Log VM ghi `error unmounting container: layer not mounted` sau lần khởi động lại trước. Cách xử lý đã dùng: dừng Docker Desktop và `com.docker.backend`, `wsl --shutdown`, mở lại Docker Desktop, bật lại DB chính, rồi dừng `dut_e2e-db-1` (lúc này dừng tức thì). Xóa container và volume E2E (`down -v`) **không** khắc phục: lượt E2E thứ ba với volume mới vẫn đạt 20/20 rồi treo ở cùng bước. Lệnh dừng không tới được VM (log VM không ghi yêu cầu), nên chỗ treo ở phía Windows của Docker Desktop 4.51.0; chưa rõ nguyên nhân. Trên máy demo, không chạy E2E ngay trước buổi demo; nếu treo, làm như trên.

## Đợt UX (22/12/2026)

- RV88: trích PDF bỏ dòng chỉ có "•"; danh sách học liệu có `source_format` ("Slide", "Mã nguồn"…); chữ "nguồn số N" thành chip nguồn; link nguồn ở Luyện tập mở cùng tab, trình đọc có "Quay lại luyện tập". C1 (ngưỡng riêng cho đoạn mã) **không đổi ngưỡng**: bộ dev có 18/18 câu lát mã đều trả lời được, không có mẫu âm để hiệu chỉnh; ghi giới hạn trong hợp đồng §5.1. Kiểm: `check.ps1` phần API 1473 passed + 1 test liệt kê trường sinh viên sửa thêm `source_format` (chạy lại đạt), `evals/` 123, Vitest 470, lint/typecheck/build. Chưa kiểm trên trình duyệt riêng cho RV88 (gộp vào lần thử trình duyệt sau UX2); học liệu demo cần xử lý lại để bỏ dòng "•" cũ.
- UX1: khung ứng dụng (breadcrumb, Ctrl+K/"/" tìm nhanh, chuông thông báo, chế độ tối, menu "?" và phím tắt, trang 404 mới), thông báo lớp, bảng `announcements`/`notifications` (migration 0011, lên/xuống/lên lại và `alembic check` sạch). Thử trên trình duyệt (CSDL demo dùng một lần, API thật, 1280 px và 360 px, sáng/tối): giảng viên đăng thông báo ghim → sinh viên thấy chuông 4 mục (thông báo lớp, học liệu, 2 bài tập), bấm thì tới trang lớp; Ctrl+K "giao trinh" tìm ra giáo trình; console không lỗi. Ở ≤ 520 px nút giao diện/phím tắt chuyển vào menu tài khoản.
- UX2: trang chủ sinh viên (dòng "Hôm nay", hạn nộp theo ngày, thẻ lớp có "đã mở X/Y" và số mục mới), trang lớp có chương thu/mở, loại tệp, thời lượng ước tính, "Đọc tiếp trang N", chấm "Mới"; banner có tên giảng viên. Không thêm `/me/dashboard`. Thử trên trình duyệt (360 px): mở giáo trình, rời ở trang 5, quay lại trang lớp thấy "Đọc tiếp trang 5", chấm "Mới" mất.
- UX3: tìm trong học liệu `/classes/{id}/search` (qua `scoped_chunks`), ghi chú/đánh dấu trang `notes`, chỉ mục GIN full-text (migration 0012). Trên CSDL demo (giáo trình 201 trang): "đệ quy" 4 kết quả (khớp đếm trực tiếp trong CSDL), 19–113 ms; Ctrl+K trong lớp → mở đúng trang 112 tô "đệ quy"; bôi đen → Ghi chú → tab Ghi chú → bấm lại tô đúng đoạn; đánh dấu trang; tab "Ghi chú" của lớp ở 360 px. `permission-reviewer`: không lỗi quyền; các điểm nhỏ đã sửa (bookmark đồng thời → chỉ mục duy nhất, PATCH rỗng → 422).
- UX4: tô màu mã (highlight.js nạp lười, tách gói `core`/ngôn ngữ), số dòng, nút sao chép ở trình đọc và câu trả lời; lời chào + 3 nút hỏi nhanh; thanh thao tác (sao chép kèm nguồn, lưu vào ghi chú, Hữu ích/Chưa đúng + lý do); "Tìm trong học liệu" khi thiếu căn cứ; bảng `answer_feedback` (migration 0013), `GET /classes/{id}/tutor-feedback` chỉ số tổng. Thử thật: giảng viên tải `Stack.cpp` (tệp tự viết) → sinh viên mở thấy tô màu, bấm "Giải thích trang này" → Ollama qwen2.5 trả lời, bấm "Hữu ích", tải lại vẫn giữ. Prompt, truy xuất và cổng không đổi.
- UX5: tab "Hỏi đáp" của lớp (danh sách + chi tiết; 360 px thành hai màn), "Hỏi giảng viên" từ menu bôi đen và từ câu trả lời trợ giảng (đính kèm bản sao câu trả lời), mặc định riêng với giảng viên, tùy chọn cả lớp/ẩn tên; giảng viên trả lời, xác nhận, ghim, ẩn, đánh dấu đã giải quyết, số câu chưa trả lời trên tab; bảng `class_questions`/`class_question_replies`/`class_question_votes` (migration 0014). Thử thật trên DB demo: sinh viên bôi đen trang 112 → gửi câu cả lớp ẩn tên → sinh viên khác thấy "Một sinh viên" (API không chứa tên) → giảng viên (360 px) nhận thông báo, trả lời, xác nhận. Giới hạn: chưa chuyển câu riêng thành câu chung; chưa chèn link trang trong trả lời.
- UX6: tệp đề (giảng viên), nộp bài kèm tối đa 5 tệp (kéo-thả, báo lỗi từng tệp trước khi gửi), nháp văn bản lưu trong `localStorage` ("Đã lưu nháp lúc …"), tệp trong lịch sử nộp, "Tải cả bài (.zip)" cho giảng viên, bình luận bài nộp hai chiều có thông báo; hạn nộp dạng "Còn 2 ngày 3 giờ"; bảng `assignment_files`/`submission_files`/`submission_comments` (migration 0015). Thử thật trên DB demo: giảng viên đính kèm `de-bai-1.md`; sinh viên nộp lần 3 với `giaithua.cpp` + `ket-qua.txt` → tải về `application/octet-stream` dạng attachment; sinh viên bình luận. Tệp mẫu do Claude tự viết.
- UX7: trang Luyện tập có lọc theo chương và Chưa làm / Sai lần gần nhất / Cần ôn hôm nay; "Bắt đầu phiên (5 câu)" và "Ôn câu sai (N)"; mỗi câu một màn, chấm tiến độ, phím 1–9 chọn phương án, Enter kiểm tra/tiếp; màn kết quả với "Ôn lại các câu sai"; báo câu hỏi lỗi và mục "Báo lỗi từ sinh viên" cho giảng viên (migration 0016). Thử thật trên DB demo: sinh viên làm phiên 5 câu chỉ bằng bàn phím (bỏ qua 1, sai 2, đúng 2 → "Đúng 2/4 câu"), báo lỗi "Đề không rõ"; giảng viên thấy báo lỗi và thông báo, đánh dấu đã xử lý; 360 px không tràn, console không lỗi.
- UX8: admin "Nhập danh sách từ CSV" ở trang Thành viên lớp (tệp mẫu, xem trước tô màu theo thao tác, nhập trọn gói, tải `mat-khau-tam.csv` một lần); tab "Bảng điểm" cho giảng viên (cột tên cố định, cuộn ngang, ô mở bài tập, "Xuất CSV" có/không điểm nháp); khối "Việc cần xử lý" ở đầu trang lớp và số việc trên trang Giảng dạy. Thử thật trên DB demo: bàn làm việc hiện "2 bài nộp chưa chấm", 3/4 sinh viên hoạt động; bảng điểm 360 px cuộn ngang được; CSV tải về đúng tiêu đề và tên tệp `bang-diem-KTLT-DEMO.csv`; nhập CSV `;` 2 dòng → 1 tạo mới + 1 đã là thành viên, mật khẩu tạm 12 ký tự đăng nhập được, không có trong log API hay `audit_events` (tài khoản thử đã xóa khỏi DB demo).
- UX9: hướng dẫn nhanh lần đầu theo vai trò (sinh viên 4 bước, giảng viên 4, quản trị 3; neo vào khối trên trang, màn hẹp nằm ở đáy; tự mở một lần trên /hoc, /giang-day, /quan-tri, mở lại bằng "Xem hướng dẫn"); thống nhất chữ "học liệu" ở trình đọc; nút "Tìm nhanh" sửa 2 lỗi axe có từ UX1 (tên truy cập khớp chữ hiển thị, độ tương phản của phím Ctrl K). E2E mới `11-ux-flows` (phiên luyện tập của sinh viên, bàn làm việc + bảng điểm + CSV của giảng viên và sinh viên bị 403, xem trước nhập CSV của quản trị không tạo tài khoản). Kiểm 22/12: `e2e.ps1` 28 passed (desktop + mobile), Vitest 515, lint/typecheck sạch, gói `index` 620,82 KB / 190,91 KB gzip (< 300 KB gzip); API không đổi so với UX8 (1648 passed, 3 skipped). Lưu ý chạy E2E: dừng `vite` dev trong `apps/web` trước, vì `npm ci` trong `e2e.ps1` gặp EPERM khi tệp esbuild đang bị khóa.
- RV89 (phát hiện khi quay video demo): trang đọc dài thêm sau mỗi câu hỏi (đo 4732 px trên cửa sổ 800 px, thanh trên cùng trôi mất) vì nhãn `sr-only` trong `.tutor-messages` không có khối định vị; thêm `position: relative`, đo lại 800 px, có E2E ở `02-citation`. Thanh trên cùng giữ một dòng từ 1101 px (đo ở 1110/1200/1280/1440; dưới khoảng 1280 px đường dẫn vị trí bị rút gọn bằng "…"). Sau khi công bố điểm không còn dòng "Đã lưu nháp.". Kiểm: `e2e.ps1` 29 passed, 1 skipped (test cuộn chỉ chạy ở màn rộng); Vitest 515; lint/typecheck/build. API không đổi, không chạy lại pytest.
- RV90 (phát hiện khi đi thử): ba nút hỏi nhanh gửi câu chỉ có số trang nên hầu như luôn bị cổng căn cứ từ chối (5/6 trang; trang 45 thì trả lời theo trang 6 sai). Nút nay gửi `focus:"page"`, máy chủ lấy thẳng các đoạn của trang đang đọc qua `scoped_chunks` (hợp đồng §5.1). Thử với qwen2.5:7b trên DB demo: 6 trang giáo trình + `Stack.cpp`, 19/21 lượt trả lời và đều dẫn đúng trang; hai lượt từ chối là nút ví dụ ở trang 101 và 150. Đây là thử tay, không phải số liệu đánh giá. Câu hỏi gõ tay và bộ đánh giá không đổi.
- RV91: câu gõ không dấu được thêm dấu trước khi truy xuất (`app/tutor/diacritics.py`; 23 câu dương gồm 20 câu dev E-R: gõ đủ dấu 20 câu qua cổng, bỏ dấu còn 3, thêm dấu lại 15; 9 câu ngoài học liệu: 1, 0, 1); câu trỏ vào trang đang mở và nút "Hỏi theo trang đang đọc" dùng `focus:"page"`; lời chào được đáp tại giao diện; đoạn trích không còn kết thúc giữa từ. Giao diện: vùng tin nhắn trợ giảng 348 px (trước khoảng 280 px, cửa sổ 1366×768), phần đầu trang lớp 274 px (trước 363 px), hướng dẫn nhanh bám theo khối khi trang tải xong, ngày giờ ở Hỏi đáp và Báo lỗi theo một kiểu. Đã thử hai prompt trả lời mới trên dev và không dùng: một bản mất trích dẫn, một bản thêm kiến thức ngoài nguồn; prompt vẫn là `answer-v2`.
- RV92: từ 1600 px trở lên, khung nội dung rộng 1560 px, chữ lớn hơn và cột trợ giảng 520–640 px (đã xem ở 1920×945; 1366 và 360 px giữ nguyên). Câu hỏi `focus:"page"` có thêm yêu cầu viết tiếng Việt: 24 lần hỏi mô hình thật trên 9 trang, 23 lần được trả lời, không còn câu tiếng Anh; 1 câu trả lời không kèm trích dẫn (trang 111); 2 câu ngoài trang đều bị từ chối.
- RV93: bỏ ký tự NUL khi trích xuất văn bản (một PDF slide dùng NUL làm dấu đầu dòng khiến PostgreSQL từ chối cả tệp); danh sách lớp chia hai cột từ 1600 px; bỏ câu "chỉ gồm học phần Kỹ thuật lập trình" ở trang chủ sinh viên.
- RV94: trang chủ giảng viên ghi số bài, số câu hỏi đang chờ (không đếm loại việc) và xếp lớp nhiều việc lên đầu; trang chủ sinh viên chỉ hiện 4 kết quả nộp gần nhất kèm tên môn, hạn còn hơn 3 ngày không tô màu cảnh báo; danh sách người dùng chia trang 10 người, thao tác gom vào một menu. Chỉ đổi giao diện, không đổi API hay quyền.
- RV95: trong ô hỏi trợ giảng, Enter gửi câu hỏi và Shift+Enter xuống dòng; ô tự xóa sau khi gửi và trả lại câu hỏi nếu gửi lỗi; các nút hỏi nhanh về trang luôn hiện; lăn chuột trên trang PDF để sang trang; PDF scan và PDF có mật khẩu báo đúng lý do thay cho câu lỗi chung. Không đổi API hay quyền. Kiểm 22/12: pytest 1687 đạt, 3 bỏ qua; Vitest 527/527; E2E 29 đạt, 1 bỏ qua (kịch bản cuộn chỉ cho màn hình rộng); xem tay ở 1920 px và 360 px với mô hình thật.
- RV96: công thức `\( … \)` và `\[ … \]` trong câu trả lời hiện dạng toán bằng KaTeX (thư viện mới `katex`, giấy phép MIT); công thức hỏng giữ nguyên chữ, không cho chèn liên kết, ảnh hay HTML. Kiểm 22/12: Vitest 530/530; E2E 29 đạt, 1 bỏ qua; xem tay ở 1920 px với mô hình thật. Không đổi API hay quyền.
