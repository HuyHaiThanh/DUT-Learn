# DUTLearn — Hợp đồng kỹ thuật v0

Trạng thái: v0.48 (23/12/2026: danh sách học liệu có `published_at`, với sinh viên thêm `opened`/`last_page` của chính mình; chi tiết lớp có `lecturers` (chỉ tên); trang chủ ghép từ các danh sách sẵn có, không thêm `/me/dashboard` — UX2; v0.47 22/12/2026: thông báo lớp `announcements`, thông báo trong ứng dụng `notifications` (tạo khi công bố học liệu/bài tập/điểm, thông báo lớp; kiểm lại quyền khi đọc), migration 0011 — UX1; v0.46 22/12/2026: danh sách học liệu có `source_format` (loại tệp gốc), trích PDF bỏ dòng chỉ có ký tự gạch đầu dòng, chữ "nguồn (số) N" thành chip nguồn, link nguồn ở Luyện tập mở cùng tab; giới hạn đo được của cổng với tệp mã nguồn — RV88; v0.45 21/12/2026: giảng viên tải lên PowerPoint/Word/OpenDocument (chuyển sang PDF bằng LibreOffice trong worker), tệp mã nguồn và notebook; chọn nhiều tệp một lần; lỗi 503 `office_converter_unavailable` — RV87; v0.44 21/12/2026: giải mã ký tự phông Symbol/Wingdings và `Ƣ/ƣ` khi trích PDF — RV86; v0.43 20/12/2026: bộ chạy E-R từ chối câu hỏi trong `data/evals/test/` khi mã băm chưa khớp `evals/test_lock.json` — RV85; v0.42 20/12/2026: câu chữ "nguồn (số) N" trong câu trả lời đổi theo số nguồn đang hiển thị — RV84; v0.41 20/12/2026: dấu `KHONG_DU_CAN_CU` ở cuối câu trả lời không lộ ra, không có trích dẫn thì coi là thiếu căn cứ — RV83; v0.40 20/12/2026: mặc định `DUT_RERANK_CANDIDATES=10`, torch CUDA trên Windows — RG2b; v0.39 20/12/2026: xếp hạng lại bằng cross-encoder và cổng theo điểm xếp hạng lại, lỗi 503 `reranker_unavailable` — RG2; v0.38 20/12/2026: tiêu đề ngữ cảnh cho đoạn, `chunks.section_path`/`embedding_ctx`, migration 0010 — RG1; v0.37 20/12/2026: CP@5 và bộ chạy/chấm mù E-G — RG3; v0.36 19/12/2026: thẻ câu nháp của GV hiện các phương án, đáp án (ghi bằng chữ) và giải thích để duyệt — RV82; v0.35 19/12/2026: chương dài hơn 30 trang liệt kê thêm các mục con trong ô "Theo mục lục" — RV79; v0.34 19/12/2026: "cấu trúc lựa chọn 1/2" (tên if/switch trong giáo trình) không bị coi là nhắc vị trí phương án — RV78; v0.33 19/12/2026: phương án trùng được nhận theo các mục liệt kê, không theo túi từ — RV77; v0.32 19/12/2026: AI đề xuất câu hỏi không lấy đoạn ghi công tác giả/bản quyền làm nguồn — RV75; v0.31 19/12/2026: tiêu đề mục lục thêm dấu cách sau số của mục — RV72; v0.30 19/12/2026: AI đề xuất câu hỏi không lấy trang mục lục làm nguồn — RV71; v0.29 19/12/2026: giao diện đánh số nguồn theo thứ tự xuất hiện trong câu trả lời — RV70; v0.28 19/12/2026: AI đề xuất câu hỏi bỏ đoạn mục tiêu bài học và câu hỏi kiểu "học xong chương này sinh viên sẽ…" — RV69; v0.27 19/12/2026: "đoạn" đứng riêng chỉ được đổi khi kết thúc cụm hoặc là chủ ngữ đầu câu; mục lục PDF hỏng không làm hỏng version — RV64; v0.26 19/12/2026: mục lục của học liệu lấy từ mục lục PDF hoặc tiêu đề Markdown, dùng trong trình đọc và để chọn khoảng trang khi AI đề xuất câu hỏi — RV58; v0.25 19/12/2026: focus không rơi về `<body>` khi điều khiển đang dùng bị gỡ — RV55, RV56; v0.24 19/12/2026: gợi ý có mã nội dòng bị ẩn kèm một dòng giải thích — RV49; v0.23 19/12/2026: danh sách học liệu của GV có `page_count` của bản đang công bố; hộp AI đề xuất câu hỏi báo số trang và lý do chưa tạo được; thanh điều hướng đánh dấu mục theo vai trò trong lớp đang xem — RV48; v0.22 19/12/2026: câu AI được chuẩn hóa để không nhắc "đoạn học liệu" sinh viên không thấy — RV46; v0.21 19/12/2026: kết quả lượt luyện tập kèm đoạn nguồn của câu AI khi sinh viên đọc được — RV45; v0.20 18/12/2026: tiêu đề tab theo `h1` của trang — RV43; v0.19 18/12/2026: điều hướng trong ứng dụng chuyển focus tới tiêu đề trang mới — RV42; v0.18 18/12/2026: đổi vai trò hệ thống kèm `expected_system_role`, máy chủ trả 409 `stale_role` khi vai trò đã đổi từ lúc mở form — RV40; v0.17 18/12/2026: câu trả lời luyện tập đang viết giữ khi rời trang; form sửa người dùng chỉ gửi vai trò khi đổi; lịch sử trợ giảng tải lại khi sang phiên bản mới của cùng học liệu — RV39; v0.16 18/12/2026: lượt luyện tập, bài nộp, sự kiện học tập và vị trí đọc kiểm lại tài khoản, lớp mở, ghi danh sinh viên dưới khóa chia sẻ giữ tới commit; thời điểm lượt luyện tập lấy sau khi khóa — RV38; v0.15 18/12/2026: giao diện giữ nội dung đã tải khi làm mới nền lỗi mạng/5xx, ẩn khi 401/403/404 hoặc khi dữ liệu cũ hơn lần bị từ chối gần nhất; tài khoản không tự gọi lại khi lỗi lúc tải — RV34–RV36; v0.14 17/12/2026: vai trò đọc lại rỗng (thành viên vừa bị xóa sau bước kiểm quyền) được xử lý như sinh viên, không bao giờ như giảng viên; danh sách bài tập trả 404 — RV32; giữ bản nháp mới hơn khi lần lưu cũ xong muộn — RV30, RV33; về chỗ đang đọc mở bản hiện hành nếu bản cũ đã bị thay — RV31; v0.13 17/12/2026: công bố điểm phải gửi điểm/nhận xét đã xem — RV27; bộ lọc gợi ý nhận thêm kiểu trả về C — RV28; giữ key lượt luyện tập qua điều hướng — RV29; v0.12 17/12/2026: kiểm lại tài khoản còn hoạt động khi lưu câu trả lời — RV24; lịch sử trả `limitation` — RV26; v0.11 17/12/2026: bỏ câu AI có phương án tham chiếu phương án khác — RV22; v0.10 17/12/2026: giữ phần chấm chưa lưu khi chuyển trang — RV20; v0.9 17/12/2026: lọc chân trang theo vị trí, bỏ dòng khai báo lặp khi vượt ngân sách, ghi chú `DUT_SPACE_GAP_RATIO`, chính xác hóa mô tả pipeline nhập theo đối chiếu mã — RV16; v0.8 17/12/2026: chỉ mục kiểm trùng sự kiện học tập, migration 0009 — RV14; v0.7 17/12/2026: định nghĩa chỉ số E-R theo đoạn, bootstrap theo cặp, `run.json` — RV13; v0.6 16/12/2026: `chat_messages.source_version_ids`, khóa khi lưu câu trả lời, kiểm lại quyền sau khi chờ khóa — đợt sửa sau review RV1; v0.5 15/12/2026: §5.4 AI đề xuất câu luyện tập; v0.4 16/11/2026: ngân sách ngữ cảnh prompt, kiểm lại mọi nguồn đã vào prompt, trợ giảng không đưa lượt trước vào prompt, ngưỡng hiệu chỉnh trên bộ dev E-R, chế độ truy xuất của bộ chạy đánh giá; v0.3 09/11/2026: quy tắc chọn ngưỡng có mục tiêu, không streaming, khôi phục dấu cách khi trích xuất, vết truy xuất cho đánh giá; v0.2 01/11: quy tắc khối mã và ngưỡng thiếu căn cứ), chủ sở hữu: Tech Lead. Mọi agent đọc file này trước khi sửa code. Thay đổi hợp đồng phải đề xuất trong báo cáo task, không tự sửa.

## 1 Ngăn xếp và phiên bản

| Thành phần | Lựa chọn | Ghi chú |
| --- | --- | --- |
| Backend | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2 (sync), Alembic, psycopg 3 | Quản lý gói bằng `uv`; khóa `uv.lock`. |
| DB | PostgreSQL 16 + pgvector (image `pgvector/pgvector:pg16`) | Docker Compose, cổng host 5433 để tránh trùng. |
| Embedding | `intfloat/multilingual-e5-small` (dim 384) qua sentence-transformers | Bắt buộc tiền tố `query: ` / `passage: `; tối đa 512 token (đoạn học liệu vượt thì báo lỗi khi xử lý; câu hỏi dài hơn chỉ bị cắt khi tạo embedding truy vấn, BM25 và prompt dùng nguyên câu — RV4); chuẩn hóa L2; cosine. |
| Xếp hạng lại (tùy chọn, RG2) | `BAAI/bge-reranker-v2-m3` (Apache-2.0) qua `sentence_transformers.CrossEncoder`, sigmoid | Mặc định tắt (`DUT_RERANKER=none`); trọng số tải vào `HF_HOME`, không commit. |
| LLM | Ollama native `http://127.0.0.1:11434`, model `qwen2.5:7b-instruct` (Q4_K_M) | Tên model cấu hình qua env `DUT_LLM_MODEL`. |
| PDF | PyMuPDF | Chỉ PDF có lớp văn bản. |
| Frontend | React 18 + TypeScript + Vite, React Router, TanStack Query, pdf.js (`pdfjs-dist`), Tailwind CSS 4 + shadcn/ui (Radix) | Quản lý gói `npm`; khóa `package-lock.json`. shadcn/ui sao mã component vào `src/components/ui` (không khóa thư viện), Radix hỗ trợ bàn phím/ARIA cho NFR tiếp cận. Thêm ở T06. |
| Test | pytest (+ testcontainers hoặc DB compose riêng `dutlearn_test`), Vitest, Playwright | |
| Lint | ruff + mypy (backend), eslint + tsc (frontend) | |

Biến môi trường (`services/api/.env.example`): `DUT_DATABASE_URL`, `DUT_DATA_DIR` (mặc định `../../data`), `DUT_SESSION_TTL_HOURS=12`, `DUT_LLM_BASE_URL`, `DUT_LLM_MODEL`, `DUT_LLM_TIMEOUT_S=90`, `DUT_EMBED_MODEL`, `DUT_RETRIEVER=dense|hybrid`, `DUT_CHUNK_CONTEXT=false|true` (RG1), `DUT_TOP_K=5`, `DUT_MIN_SCORE_DENSE`, `DUT_MIN_SCORE_HYBRID` (mặc định 0,0 đến khi T14c khóa), `DUT_PREFER_MATERIAL_BONUS=0.02`, `DUT_PREFER_PAGE_BONUS=0.01` (chỉ đổi thứ hạng, không đổi điểm cosine), `DUT_LLM_NUM_CTX=4096`, `DUT_LLM_MAX_TOKENS=512`, `DUT_PROMPT_CHARS_PER_TOKEN=2.5` (hiệu chỉnh 17/11 bằng `prompt_eval_count` thật: tỷ lệ token thật/ước lượng ≤ 0,92), `DUT_PROMPT_TEMPLATE_OVERHEAD=64`, `DUT_PROMPT_SAFETY_MARGIN=0.15`, `DUT_RERANKER=none|bge`, `DUT_RERANK_MODEL=BAAI/bge-reranker-v2-m3`, `DUT_RERANK_CANDIDATES=10` (20/12: 10 ứng viên đạt p95 GPU ≤ 0,5 s, chất lượng dev như 20), `DUT_RERANK_MAX_LENGTH=1024`, `DUT_RERANK_BATCH=8`, `DUT_MIN_SCORE_RERANK=0.0` (RG2), `DUT_MIN_SCORE_DENSE_CTX`, `DUT_MIN_SCORE_HYBRID_CTX` (RG1; không đặt thì dùng ngưỡng dense/hybrid tương ứng), `HF_HOME` (đặt ở ổ D:).

**Nhà cung cấp LLM (T15d, chỉ cho bản demo trực tuyến).** `DUT_LLM_PROVIDER=ollama|openai` (mặc định `ollama`). `openai` = API chat tương thích OpenAI (`POST {DUT_LLM_BASE_URL}/chat/completions`, khóa `DUT_LLM_API_KEY`, không bao giờ ghi log), dùng chung hàng đợi 1 slot, timeout và mã lỗi với Ollama; HTTP 429 của nhà cung cấp → 429 `llm_busy`; khối `<think>…</think>` bị bỏ trước khi phân tích citation. **Mọi thực nghiệm và số liệu trong quyển dùng `ollama` + Qwen2.5-7B**; bản demo trực tuyến phải ghi rõ mô hình đang dùng. `DUT_COOKIE_SECURE=true` bắt buộc khi phục vụ qua HTTPS công khai. Đóng gói demo: `deploy/hf-space/` (xem `docs/engineering/DEPLOY_DEMO.md`).

## 2 Cấu trúc thư mục

```text
services/api/app/
  main.py               # tạo app, đăng ký router (Tech Lead sở hữu)
  config.py  db.py  deps.py  errors.py
  auth/  admin/  courses/  materials/  ingest/  rag/  tutor/  assignments/  practice/  progress/
    (mỗi module: models.py, schemas.py, service.py, router.py)
services/api/alembic/   # migration: mỗi wave chỉ một agent tạo migration
services/api/tests/
apps/web/src/  api/ (client sinh từ OpenAPI)  pages/  components/  features/<module>/
infra/docker-compose.yml   scripts/backup.ps1   scripts/restore.ps1
evals/   data/ (gitignore)
```

## 3 Mô hình dữ liệu (bảng chính)

Mọi bảng có `id` (UUID v4, server sinh), `created_at`, `updated_at` (timestamptz UTC) trừ khi ghi khác.

| Bảng | Cột chính | Ràng buộc |
| --- | --- | --- |
| users | email (unique, lower), full_name, password_hash, system_role `admin|user`, is_active | |
| sessions | user_id, token_hash (unique, SHA-256 của token), expires_at, revoked_at, user_agent | Token gốc chỉ nằm trong cookie. |
| courses | code (unique), name | |
| classes | course_id, code, term, status `open|closed`, content_version INT default 0 | unique(course_id, code, term); content_version tăng trong cùng transaction với mọi publish/supersede/đổi visibility và với revoke làm mất bản đang hiệu lực (revoke bản không active không tăng) |
| class_members | class_id, user_id, role `lecturer|student` | unique(class_id, user_id) |
| lessons | class_id, title, position, is_published | |
| materials | class_id, lesson_id NULL, title, kind `pdf|text`, visibility `students|lecturers`, source_note, license_note, active_version_id NULL | active_version_id trỏ đến bản `published` duy nhất |
| material_versions | material_id, version_no, status `uploaded|processing|ready|failed|published|superseded|revoked`, storage_key, checksum_sha256, original_filename, size_bytes, page_count, quality_report JSONB, error, processing_started_at, published_at/by, revoked_at/by, created_by | unique(material_id, version_no); unique một bản `published` mỗi material (partial index) |
| chunks | version_id (ON DELETE CASCADE), ordinal (unique theo version), kind `text|code`, page_index (0-based), page_index_end, page_label, char_start, char_end, code_block_id NULL, part_no NULL, text, token_count, embedding vector(384), section_path NULL (RG1, migration 0010: đường dẫn mục lục `Chương › Mục`), embedding_ctx vector(384) NULL (RG1: embedding của `tên học liệu › đường dẫn\nvăn bản`, chỉ dùng để tìm) | index (version_id); chỉ tạo khi version thuộc material |
| chat_sessions | user_id, class_id, lesson_id NULL, material_id NULL | |
| chat_messages | session_id, role `user|assistant`, mode `answer|hint`, content, status `ok|insufficient_evidence|error`, error_code, retriever, model, prompt_version, latency_ms, request_id, asker_role `lecturer|student` (CR, migration 0007: vai trò của người hỏi trong lớp **tại thời điểm hỏi**, ghi cho cả tin user và assistant), source_version_ids `uuid[]` NOT NULL DEFAULT `{}` (RV1, migration 0008: **mọi** version có đoạn đã đưa vào prompt, kể cả không được trích; tin user và tin không gọi LLM để rỗng) | |
| citations | message_id, chunk_id, version_id, page_index, excerpt, ordinal | |
| assignments | class_id, lesson_id NULL, title, instructions, criteria (text), due_at, status `draft|published|closed` | |
| submissions | assignment_id, student_id | unique(assignment_id, student_id) |
| submission_versions | submission_id, version_no, content, submitted_at | unique(submission_id, version_no) |
| grade_revisions | submission_version_id, revision_no, grade NUMERIC(4,2) NULL, comment, criteria_snapshot, created_by, status `draft|published`, published_at, published_by | bất biến sau khi `published`; sửa điểm = revision mới; điểm hiện hành = revision published mới nhất |
| idempotency_keys | user_id, operation, key, payload_hash, response_ref_type, response_ref_id | unique(user_id, operation, key); cùng hash → trả kết quả cũ; khác hash → 409 `idempotency_conflict` |
| practice_questions | class_id, lesson_id NULL, kind `mcq|short`, stem, options JSONB, answer_key, explanation, source_chunk_id NULL, source_version_id NULL, origin `ai|lecturer`, status `draft|approved|published|retired`, supersedes_id NULL, approved_by/at, published_at | answer_key/explanation không bao giờ vào chunks; sửa câu đã `published` = tạo câu mới `supersedes_id`, câu cũ `retired` |
| practice_attempts | question_id, student_id, question_snapshot JSONB, response, is_correct NULL, submitted_at | chống trùng qua idempotency_keys (operation `practice_attempt`) |
| reading_positions | user_id, material_id, version_id, page_index, updated_at | unique(user_id, material_id); chỉ trả về khi version còn hiệu lực và người dùng còn quyền đọc (T10/T13) |
| learning_events | user_id, class_id, type `material_opened|question_asked|citation_opened|submission_created|practice_attempted|feedback_viewed`, ref_type, ref_id, occurred_at | không có updated_at; chỉ mục `(class_id, user_id)` và `ix_learning_events_dedup (user_id, type, ref_id, occurred_at)` cho kiểm trùng 10 phút (RV14, migration 0009) |
| audit_events | actor_id, action, target_type, target_id, detail JSONB | |
| announcements | class_id (ON DELETE CASCADE), title (1–200), body (≤ 5.000, văn bản thuần), pinned, created_by | UX1, migration 0011; chỉ mục `(class_id, created_at)` |
| notifications | user_id, class_id, type `material_published|assignment_published|grade_published|announcement|question_new|question_answered|practice_reported|submission_comment`, ref_type `material|assignment|announcement|question|practice`, ref_id, title (≤ 200), read_at NULL | UX1, migration 0011; không `updated_at`; chỉ mục `(user_id, created_at)` và `(user_id) WHERE read_at IS NULL`. Chỉ lưu tiêu đề, không lưu nội dung học liệu |

## 4 Quy tắc quyền (máy chủ)

Hàm trung tâm trong `deps.py`/`auth/policy.py`, không viết lại trong router:

- `require_user()` → user từ cookie `dut_session`; 401 nếu không hợp lệ/hết hạn/thu hồi.
- `require_admin()` → `system_role == admin`.
- `class_role(user, class_id)` → `lecturer|student|None`. Admin **không** mặc nhiên có quyền đọc nội dung học thuật.
- Sinh viên: chỉ đọc lớp `open` đã ghi danh; học liệu `visibility=students` có `active_version` `published`; câu luyện tập `published` (schema không có answer_key/explanation trước khi nộp); bài nộp và feedback `published` của chính mình.
- Giảng viên: toàn quyền nghiệp vụ trong lớp mình là `lecturer`.
- Tài nguyên không có quyền trả **404** (không lộ tồn tại), thiếu vai trò trên lớp đã biết trả 403.

Truy xuất cho trợ giảng (bất biến I2) — điều kiện SQL bắt buộc:

```sql
chunks.version_id = materials.active_version_id
AND material_versions.status = 'published'
AND materials.visibility = 'students'      -- với người hỏi là sinh viên
AND materials.class_id = :class_id
AND :user là thành viên của :class_id
```

## 5 API v0 (tiền tố `/api`)

Lỗi chung: `{"error": {"code": "string_snake", "message": "tiếng Việt", "request_id": "...", "details": {} }}` (`details` tùy chọn, chỉ chứa dữ liệu an toàn để hiển thị). Mọi response có header `X-Request-ID`. Request ghi (POST/PUT/PATCH/DELETE) phải có header `X-DUT-CSRF: 1`.

| Method | Path | Vai trò | Ghi chú |
| --- | --- | --- | --- |
| POST | /auth/login | — | `{email,password}` → set cookie; giới hạn 5 lần sai/15 phút/email. Lỗi 401 `invalid_credentials` kèm `error.details.attempts_remaining` (số lần còn lại trước khi khóa, tính theo email đã gửi, kể cả email không tồn tại — để không lộ tài khoản); 429 `too_many_attempts` kèm `error.details.retry_after_seconds` |
| POST | /auth/logout | user | thu hồi phiên |
| GET | /auth/me | user | `{id,email,full_name,system_role,classes:[{class_id,role}]}` |
| POST/GET | /admin/users, /admin/courses, /admin/classes, /admin/classes/{id}/members | admin | CRUD tối thiểu |
| GET | /classes | user | lớp `open` mà tôi là thành viên: `[{id, course_id, code, term, status, content_version, course_code, course_name, role}]` (T05) |
| GET | /classes/{id} | member | gồm lessons đã công bố (GV thấy cả nháp); `lecturers` là danh sách họ tên GV (UX2) |
| POST/PATCH | /classes/{id}/lessons, /lessons/{id} | lecturer | |
| GET | /classes/{id}/materials | member | SV: chỉ bản công bố; GV: `page_count` là số trang của bản đang công bố (`null` khi chưa có), không phải bản mới tải lên (RV48). Mỗi mục có `source_format` `pdf|slides|document|code|notebook|text|markdown|null` suy từ đuôi `original_filename` (SV: bản đang công bố; GV: bản đang công bố, chưa có thì bản mới nhất), để giao diện ghi "Slide", "Mã nguồn" thay cho kiểu đọc `pdf|text` (RV88). `published_at` là lúc công bố bản đang hiệu lực. Riêng SV: `opened` (người gọi đã có sự kiện `material_opened` với học liệu này) và `last_page` (trang 0-based trong `reading_positions` của người gọi, chỉ khi vị trí thuộc đúng bản đang công bố, ngược lại `null`) — UX2 |
| POST | /classes/{id}/materials | lecturer | multipart, một tệp ≤ 50 MB: PDF; PowerPoint/Word/OpenDocument (`pptx ppt docx doc odp odt`, RV87); hoặc UTF-8: TXT/MD, notebook `ipynb`, mã nguồn (`c h cpp cc cxx hpp java py js ts cs sql go kt php`) → material + version 1 `uploaded`, kích hoạt ingest. `kind=pdf` cho PDF và Office, `text` cho phần còn lại. Đuôi khác → 415 `unsupported_media_type`; tệp Office khi máy chủ không có LibreOffice → 503 `office_converter_unavailable` ("Máy chủ chưa cài bộ chuyển đổi PowerPoint/Word. Hãy lưu tệp thành PDF rồi tải lên."), không tạo gì. Giao diện cho chọn nhiều tệp: gửi lần lượt, mỗi tệp một học liệu (tiêu đề lấy theo tên tệp), báo riêng tệp lỗi |
| POST | /materials/{id}/versions | lecturer | tải bản mới; cùng nhóm với `kind` (học liệu `pdf` nhận PDF/Office, `text` nhận TXT/MD/notebook/mã nguồn), khác nhóm → 422 |
| GET | /material-versions/{id} | lecturer | trạng thái + quality_report |
| POST | /material-versions/{id}/publish | lecturer | chỉ từ `ready`; bản cũ → `superseded`; nguyên tử |
| POST | /material-versions/{id}/revoke | lecturer | → `revoked`; nếu là active thì active=NULL |
| PATCH | /materials/{id} | lecturer | đổi title/visibility/lesson; đổi visibility tăng content_version |
| POST | /material-versions/{id}/reprocess | lecturer | từ `failed` |
| GET | /material-versions/{id}/file | member có quyền | stream tệp của version, `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`: PDF `application/pdf`, MD `text/markdown`, mã nguồn/notebook/TXT `text/plain; charset=utf-8`, tệp Office chưa chuyển `application/octet-stream`; tên tải về đổi đuôi theo tệp thật (`OOP3.pptx` → `OOP3.pdf`) |
| GET | /material-versions/{id}/pages/{page}/text | member có quyền | cho đánh dấu đoạn. `page` = page_index **0-based**; trả `{page_index, page_label, text, chunks:[{id, ordinal, kind, char_start, char_end}]}` + header `X-Page-Count`, `X-Material-Kind`. URL trình đọc phía web dùng `?page=` **1-based** và `&hl=START-END` (T10) |
| GET | /material-versions/{id}/outline | member có quyền | (RV58) cùng quy tắc đọc với dòng trên (404 khi không đọc được, 409 khi version `failed`); trả `{entries:[{level, title, page_index, page_end}]}` theo thứ tự trong tài liệu, `page_index`/`page_end` **0-based**, `page_end` = trang trước mục kế tiếp cùng cấp hoặc cấp cao hơn (không có thì trang cuối); `Cache-Control: private, no-store`. Học liệu không có mục lục trả `entries: []` |
| POST | /tutor/ask | member | xem 5.1 |
| GET | /tutor/sessions?class_id= , /tutor/sessions/{id}/messages | owner | |
| GET | /citations/{id}/open | owner + còn quyền | `{version_id,page_index,excerpt,char_start,char_end}` hoặc 410 `source_revoked` |
| CRUD | /classes/{id}/assignments, /assignments/{id} | lecturer (ghi), member (đọc published) | |
| POST | /assignments/{id}/submissions | student | `{content, idempotency_key}` |
| GET | /assignments/{id}/submissions | lecturer | |
| POST | /submission-versions/{id}/grades, /grade-revisions/{id}/publish | lecturer | publish nhận `{grade, comment}` của bản nháp người chấm đã xem; khác bản nháp đang lưu (tab khác vừa sửa) → 409 `grade_changed`, không công bố (RV27) |
| POST | /classes/{id}/practice/generate | lecturer | `{material_id, page_from, page_to, count}` → câu `draft` |
| PATCH | /practice/{id} ; POST /practice/{id}/approve, /publish, /retire | lecturer | |
| GET | /classes/{id}/practice | member | SV: published, không answer_key |
| POST | /practice/{id}/attempts | student | `{response, idempotency_key}`; trả kết quả + giải thích sau nộp, kèm `source` `{version_id, material_title, page_index, page_label, char_start, char_end}` của câu AI khi sinh viên đọc được phiên bản nguồn ngay lúc đó (cùng quy tắc với trình đọc: bản đang công bố, hiển thị cho sinh viên, đúng lớp), ngược lại `null`; `GET /practice/{id}/attempts/me` cũng vậy (RV45). Web giữ lượt chưa nhận kết quả (đáp án + key) trong `sessionStorage` (`dutlearn:draft:`), nên gửi lại sau khi chuyển trang vẫn dùng key cũ, không ghi thêm lượt (RV29) |
| POST | /events | member | chỉ các type phía client (material_opened, citation_opened, feedback_viewed) |
| GET | /classes/{id}/progress/me ; /classes/{id}/progress | student ; lecturer | Tách `activity` (học liệu đã mở/tổng đã công bố, câu hỏi đã hỏi) và `results` (bài đã nộp/tổng, điểm đã công bố, luyện tập đúng/đã làm). Chỉ tính từ sự kiện và kết quả thật (T23) |
| PUT | /reading-position | member | `{material_id, version_id, page_index}`; GET /me/continue → vị trí đọc gần nhất còn hiệu lực hoặc `null` (T13) |
| GET | /classes/{id}/announcements | member | ghim trước rồi mới nhất, tối đa 50; `{id, class_id, title, body, pinned, created_at, updated_at, author_name}` (UX1) |
| POST | /classes/{id}/announcements | lecturer | `{title, body, pinned}`; tạo thông báo `announcement` cho mọi sinh viên của lớp trong cùng transaction |
| PATCH/DELETE | /announcements/{id} | lecturer của lớp | không phải thành viên → 404, sinh viên → 403 |
| GET | /me/notifications?limit=30&before= | user | `{items, due_soon, unread_count}`. Mỗi mục `{id, type, class_id, class_code, title, created_at, read_at, target}`. Bỏ mục của lớp người dùng không còn là thành viên, hoặc lớp đã đóng (với sinh viên). `target` `{kind: material|assignment|class|question|practice, class_id, id, version_id}` **tính lại khi đọc**: học liệu thu hồi/không có bản công bố/chuyển "chỉ giảng viên" (với sinh viên), bài tập về nháp, thông báo lớp đã xóa → `null` ("Nội dung không còn khả dụng"). `due_soon`: bài tập `published` có hạn trong 24 giờ tới mà sinh viên chưa nộp, tính khi đọc, không lưu (UX1) |
| POST | /me/notifications/read | user | `{ids: [≤100]}` hoặc `{all: true}`; chỉ đánh dấu mục của chính mình |

**Trang chủ sinh viên (UX2).** Không có endpoint `/me/dashboard` như brief dự kiến: trang chủ ghép từ `/classes`, `/classes/{id}/materials` (`opened`, `published_at`) và `/classes/{id}/assignments` (`my_versions`, `my_grade_published`), nên mọi số liệu đi qua đúng các kiểm tra quyền sẵn có. `GET /classes/{id}` thêm `lecturers: string[]` (họ tên giảng viên của lớp, không email), cùng quyền đọc như chi tiết lớp.

**Thông báo (UX1).** Ghi trong cùng transaction với sự kiện gốc, không gửi email: công bố học liệu `visibility=students` (bản đầu "Học liệu mới", bản sau "Học liệu đã cập nhật") và đăng thông báo lớp → mọi sinh viên của lớp; bài tập chuyển `draft → published` lần đầu → sinh viên; công bố điểm → sinh viên chủ bài. Người gây ra sự kiện không nhận. Giao diện làm mới mỗi 60 giây và khi cửa sổ được focus lại (không WebSocket).

Ghi của sinh viên (RV38): `POST /practice/{id}/attempts` và `POST /assignments/{id}/submissions` khóa chia sẻ (`FOR SHARE`), theo thứ tự, hàng `users`, `classes`, `class_members` của người nộp (sau khóa câu hỏi/bài tập) và giữ tới commit; tài khoản bị khóa → 403, lớp không mở hoặc mất ghi danh → 404, không còn là sinh viên → 403. `practice_attempts.submitted_at` lấy giờ máy chủ sau khi giữ khóa (không dùng `now()` của đầu transaction), nên "lần cuối" là lượt được ghi sau cùng. `POST /events` và `PUT /reading-position` cũng kiểm lại quyền sau khi giữ khóa: sự kiện khóa `classes` (KEY SHARE), `class_members` (SHARE) rồi `users` (NO KEY UPDATE); vị trí đọc khóa `classes`, học liệu, phiên bản, `class_members` rồi `users` (SHARE). Lớp đứng trước học liệu như công bố/thu hồi; ghi danh đứng trước tài khoản vì admin xóa/sửa ghi danh giữ hàng ghi danh rồi mới khóa tài khoản của chính mình.

### 5.1 Hợp đồng trợ giảng

Request:

```json
{"class_id":"uuid","lesson_id":"uuid|null","material_id":"uuid|null","page_index":3,
 "session_id":"uuid|null","mode":"answer|hint","question":"string ≤ 2000 ký tự"}
```

Response 200:

```json
{"session_id":"uuid","message_id":"uuid","status":"ok|insufficient_evidence",
 "answer":"markdown, citation dạng [1], [2]",
 "citations":[{"id":"uuid","ordinal":1,"material_id":"uuid","material_title":"...","version_id":"uuid",
               "page_index":3,"page_label":"4","excerpt":"..."}],
 "limitation":"string|null","retriever":"dense","model":"qwen2.5:7b-instruct","latency_ms":4210,"request_id":"..."}
```

`ordinal` là số của đoạn trong prompt (theo thứ hạng truy xuất) và là số được lưu, dùng cho đánh giá. Giao diện hiển thị nguồn đánh số lại theo thứ tự câu trả lời trích lần đầu (nguồn được nhắc trước là "1"), áp dụng cho nhãn trích dẫn, danh sách nguồn và thanh "Đang xem nguồn" của trình đọc (RV70). Khi câu trả lời nhắc nguồn bằng chữ ("trong nguồn số 2"), giao diện đổi số đó theo cùng cách đánh số; số không thuộc nguồn được trích giữ nguyên (RV84). Từ RV88, "nguồn (số) N" của một nguồn được trích hiển thị thành "học liệu" kèm chip nguồn đó (không lộ cách đánh số trong prompt), cho cả chế độ trả lời và gợi ý.

Lỗi: 503 `llm_unavailable`, 504 `llm_timeout`, 429 `llm_busy` (hàng đợi đầy hoặc chờ > 30 s), 409 `source_changed` (nguồn bị thay/thu hồi trong lúc sinh), 500 `context_overflow` (một đoạn cũng không vừa ngân sách ngữ cảnh — lỗi cấu hình). Trích dẫn (T12b, `answer-v2`): chỉ xét ngoài khối ``` và `inline code`; chấp nhận `[1]`, `[1, 2]`, `[1-3]`, `[1][2]` và dạng mô hình hay viết `[n1]`, `[nguồn 1]`; `[…]` đứng ngay sau chữ cái ASCII, `_`, `]`, `)` là cú pháp mảng, giữ nguyên; số ngoài 1..m bị xóa. Câu trả lời mô hình bắt đầu bằng `KHONG_DU_CAN_CU` được coi là "LLM tự báo thiếu căn cứ" → `status=insufficient_evidence`.

| HTTP | Mã lỗi | Thông báo |
| --- | --- | --- |
| 503 | `embedding_unavailable` | Mô hình tìm kiếm chưa sẵn sàng. Vui lòng thử lại sau. |
| 503 | `office_converter_unavailable` | Máy chủ chưa cài bộ chuyển đổi PowerPoint/Word. Hãy lưu tệp thành PDF rồi tải lên. (RV87, khi tải lên) |
| 503 | `reranker_unavailable` | Mô hình xếp hạng chưa sẵn sàng. Vui lòng thử lại sau. (chỉ khi bật RG2) |

`LLMClient`: semaphore 1 request đang sinh, hàng đợi tối đa 3. Dev gọi `http://127.0.0.1:11434`; trong Compose gọi `http://host.docker.internal:11434` (kiểm chứng ở T04).

Quy trình máy chủ: kiểm quyền → truy xuất top-k trong phạm vi (ưu tiên tài liệu/trang đang mở nếu có, không loại các nguồn khác) → nếu **điểm cổng cao nhất** trong các đoạn cuối cùng — điểm cosine (với cả dense và hybrid — không dùng điểm RRF), hoặc điểm xếp hạng lại khi bật reranker (RG2) — < ngưỡng của cấu hình đang chạy (`DUT_MIN_SCORE_DENSE` / `DUT_MIN_SCORE_HYBRID`; `DUT_MIN_SCORE_DENSE_CTX` / `DUT_MIN_SCORE_HYBRID_CTX` khi bật tiêu đề ngữ cảnh RG1; `DUT_MIN_SCORE_RERANK` khi bật reranker RG2, hiệu chỉnh trên dev cùng một quy tắc, khóa trước test) thì trả `insufficient_evidence` không gọi LLM → dựng prompt (`prompt_version` cố định trong code, các đoạn đánh số [1..k]) trong **ngân sách ngữ cảnh** (dưới) → gọi LLM → phân tích các `[n]` trong câu trả lời, **loại mọi số không thuộc 1..k**, chỉ lưu citation hợp lệ → nếu không còn citation hợp lệ và LLM không tự báo thiếu căn cứ thì gắn `limitation` (LLM tự báo thiếu căn cứ = câu trả lời bắt đầu bằng `KHONG_DU_CAN_CU` → `insufficient_evidence`; dấu này nằm ở chỗ khác thì luôn bị xóa khỏi câu trả lời, và nếu không còn citation hợp lệ thì cũng trả `insufficient_evidence` — RV83) → **kiểm lại** (truy vấn SQL I2) **mọi version có đoạn đã đưa vào prompt** (không chỉ version được trích) còn là active/published/visible; nếu không → bỏ câu trả lời, trả 409 `source_changed` → lưu message + citations + latency.

**Ngân sách ngữ cảnh.** Prompt (system + các đoạn + câu hỏi) cộng `max_tokens` (mặc định 512) không được vượt `DUT_LLM_NUM_CTX` (mặc định 4096), chừa biên an toàn; Ollama tự cắt prompt quá dài mà không báo lỗi. Số token ước trước khi gọi (tokenizer của Qwen, hoặc ước theo ký tự với biên đã hiệu chỉnh bằng `prompt_eval_count`); vượt thì bỏ dần đoạn hạng thấp nhất (đánh dấu `used_in_prompt=false` trong vết) và ghi log cảnh báo (không ghi nội dung). Sau khi gọi, log `prompt_eval_count`.

**Không dùng lượt trước.** Mỗi câu hỏi được xử lý độc lập: prompt **không** chứa các lượt trước của session; `chat_sessions` chỉ để lưu và hiển thị lịch sử. Câu hỏi phải tự đủ nghĩa (giới hạn có chủ đích: tiết kiệm ngân sách ngữ cảnh, đơn giản hóa I4).

**Chọn ngưỡng thiếu căn cứ (khóa trước test).** Ngưỡng chỉ phụ thuộc điểm truy xuất nên hiệu chỉnh trên **bộ dev E-R** (các câu trả lời được) cộng ≥ 8 câu không trả lời được, trong đó ≥ 1/2 là câu gần miền (khái niệm lập trình không có trong học liệu) và mỗi câu đã được kiểm là không có trong toàn bộ học liệu (ngoài học liệu hoặc ngoài môn — đều đi nhánh `insufficient_evidence`, không có bộ phân loại riêng). Với mỗi cấu hình, quét các ngưỡng ứng viên trên điểm cosine cao nhất; chọn ngưỡng **tối đa hóa tỷ lệ từ chối đúng câu không trả lời được** với ràng buộc **từ chối nhầm câu trả lời được ≤ 10%**; hòa thì chọn ngưỡng thấp hơn. Ghi ngưỡng, bảng quét và hash bộ dev vào `evals/runs/<run_id>/`.

**Không streaming.** Phản hồi chỉ trả sau bước kiểm lại nguồn ở trên; streaming từng token sẽ làm I4 không thực hiện được (token đã gửi không thu hồi). Độ trễ cao xử lý bằng giảm k/độ dài đoạn và trạng thái chờ ở giao diện.

**Vết truy xuất (cho đánh giá, không thuộc API).** Hàm truy xuất trả kèm danh sách `(chunk_id, version_id, page_index, rank, cosine, bm25_score|null, rrf_score|null, rerank_score|null, retrieval_rank|null, used_in_prompt)` cùng `gate_kind` (`cosine`/`rerank`), `top_score` và, khi xếp hạng lại, `candidate_spans` (trang của mọi ứng viên theo thứ tự trước khi xếp lại, để phân tầng lỗi `rerank`) và thời gian từng bước. Bộ chạy đánh giá ghi mỗi câu một dòng vào `evals/runs/<run_id>/trace.jsonl`, nối bằng `request_id`. Không thêm cột/bảng DB; response cho sinh viên không chứa điểm số. Bộ chạy đánh giá gọi truy xuất với `material_id`/`page_index` = null (không ưu tiên trang đang mở, vẫn trong phạm vi lớp); E-R gọi thẳng hàm truy xuất, không qua LLM, lấy top-10 (MRR@10) trong khi prompt dùng `DUT_TOP_K`; E-G chạy temperature 0, seed 42 và ghi vào cấu hình lượt chạy.

**Chỉ số E-R (khóa ở RV13, trước tập test).** Với mỗi câu có đáp án: rank = vị trí (1-based, theo thứ tự trả về) của **đoạn đầu tiên** trong top-10 có khoảng trang `[page_index+1, page_index_end+1]` giao với `accepted_pages`; đoạn trải nhiều trang chiếm một rank, đoạn trùng trang vẫn chiếm rank riêng. Hit@5 = 1 nếu rank ≤ 5; RR@10 = 1/rank, không tìm thấy trong top-10 → 0. Câu không có đáp án không vào mẫu số Hit/MRR, chỉ dùng hiệu chỉnh ngưỡng. Một định nghĩa duy nhất: `app.rag.retriever.first_relevant_rank`, dùng cho cả runner và `evals/er/analyze.py`. **CP@5** (RG3, khóa trước tập test): với 5 đoạn đầu, `rel_i = 1` nếu đoạn hạng i giao `accepted_pages` theo cùng quy tắc; CP@5 = Σ(precision@i · rel_i) / Σ rel_i, bằng 0 khi không có đoạn liên quan trong top-5 — đo mức nhiễu của các đoạn đưa vào prompt; định nghĩa duy nhất `app.rag.retriever.context_precision`. Khoảng tin cậy: bootstrap theo câu (10.000 lần, seed 42, phân vị 2,5/97,5); so sánh hai cấu hình dùng bootstrap **theo cặp** trên chênh lệch từng câu (`--compare`). Bootstrap theo chương làm ở T24 trên tập test (câu có trang vàng thuộc nhiều chương gán theo chương của trang vàng đầu tiên). Mỗi lượt chạy ghi `run.json` (hash bộ câu hỏi, retriever, k, model embedding, commit và cờ dirty của checkout chứa mã — chỉ tính tệp đã theo dõi, version_id); bộ phân tích từ chối trace có ID hoặc hash bộ câu hỏi không khớp (chấm lại bằng nhãn đã sửa phải dùng `--relabel`, ghi cả hai hash).

**Khóa tập test cho E-R (RV85).** `python -m app.rag.retriever --questions` với tệp nằm trong `<DUT_DATA_DIR>/evals/test/` (đường dẫn tương đối tính từ `services/api`) hoặc trong `data/evals/test/` của bản checkout chỉ chạy khi mã băm của tệp bằng `questions.sha256` trong `evals/test_lock.json`; chưa khóa, lệch hoặc tệp khóa hỏng thì dừng với thông báo lỗi trước khi truy cập CSDL. Trong image API (không có bản checkout) chỉ kiểm thư mục thứ nhất; nạp mô-đun không đọc tệp khóa, như `run_eg.py` và `run_hint.py`. Tệp suy ra từ tập test (ví dụ `to_er.py` cho phân tích tầng) đặt trong thư mục lượt chạy, không đặt cạnh tệp đã khóa.

**E-G (RG3).** `evals/eg/run_eg.py` gọi API thật ở chế độ `answer`, mỗi câu một phiên mới, preference null; cấu hình do biến môi trường của API quyết định và runner dừng khi `retriever` trả về khác `--config`; tập test chỉ chạy khi mã băm khớp `evals/test_lock.json`; không tự thử lại câu lỗi. `evals/eg/blind.py` gộp các lượt chạy của cùng tệp câu hỏi thành phiếu xáo trộn không có nhãn cấu hình/mô hình (khóa riêng `key.json`), mở khóa và tính: điểm 0–4 + CI bootstrap theo câu, tỷ lệ ≥ 3, nguồn hỗ trợ, bịa, từ chối đúng/nhầm (lấy từ `status`), so cặp bằng bootstrap theo cặp và McNemar chính xác; `agreement` tính kappa có trọng số tuyến tính cho lần chấm lại. `evals/eg/layers.py` gán tầng lỗi sớm nhất từ vết E-R trên cùng các câu. Chi tiết: `evals/eg/README.md`, rubric `evals/eg/RUBRIC.md`.

Đọc lịch sử: `MessageResponse` có `model` (tin của trợ giảng) và `limitation` (RV26: câu trả lời `ok` không có citation nào → cùng cảnh báo như lúc hỏi, suy lại khi đọc; `null` với tin bị rút); với người xem là sinh viên, message assistant có citation trỏ tới version không còn hiệu lực **hoặc có `asker_role` khác `student`** (câu trả lời sinh ra lúc người đó còn là giảng viên, có thể dựa trên học liệu `visibility=lecturers` không được trích) trả `content=null`, `status=source_withdrawn` và thông báo thay thế, không kèm citation; bản gốc giữ trong DB. (RV1) Tập version phải còn hiệu lực = version của citation **∪** `source_version_ids`; một version trong tập không còn hiệu lực với người xem → `source_withdrawn`. Tin tạo trước migration 0008 (mảng rỗng) chỉ kiểm theo citation — giới hạn đã biết.

Lưu câu trả lời (RV1): bước kiểm lại nguồn cuối cùng và bước ghi tin nhắn nằm trong **cùng một transaction**, sau khi khóa chia sẻ (`FOR SHARE`), theo thứ tự, hàng `users` của người hỏi, hàng `classes`, hàng `class_members` của người hỏi và các hàng `materials` của mọi version trong prompt. Công bố/thu hồi/đổi visibility khóa `materials FOR UPDATE`; đóng lớp khóa `classes FOR UPDATE`; đổi vai trò/xóa thành viên khóa `class_members FOR UPDATE`; khóa tài khoản khóa `users FOR UPDATE` — nên hai phía tuần tự hóa. Tài khoản đã bị khóa hoặc nguồn không còn hiệu lực sau khi lấy khóa → 409 `source_changed`, không lưu câu trả lời (RV24 thêm điều kiện tài khoản, I1).

Kiểm lại quyền sau khi chờ khóa (RV1): thao tác ghi đặc quyền (admin sửa thành viên/lớp/người dùng; giảng viên công bố/thu hồi/tải phiên bản/sinh câu/duyệt/chấm) phải đọc lại vai trò người thực hiện **sau** khi đã lấy khóa hàng đích; mất quyền → 403 (vai trò lớp) hoặc 404 (không còn là thành viên), không ghi gì.

Thứ tự khóa liên quan bài học (RV4): ghi bài học (sửa/xóa/sắp xếp/công bố) khóa hàng bài học `FOR NO KEY UPDATE` (404 nếu đã bị xóa) → lớp `FOR NO KEY UPDATE` → kiểm lại vai trò. Mọi thao tác tạo/sửa bản ghi tham chiếu bài học (câu luyện tập, học liệu, bài tập) khóa lớp **trước**, rồi mới đọc/khóa bài học `FOR KEY SHARE` (kiểm tra khóa ngoại). Không khóa bài học `FOR UPDATE` trước khi chờ lớp, cũng không giữ `FOR KEY SHARE` bài học khi chờ lớp — cả hai tạo chu kỳ chờ (deadlock) với nhánh còn lại.

Hybrid (T16): tập tài liệu BM25 = kết quả SQL I2 (`scoped_chunks`); BM25 Okapi tự viết (k1 1,5, b 0,75), tokenizer `\w+` + toán tử C (NFC, casefold), thuật ngữ = âm tiết + bigram âm tiết liền kề, không stopword; cache chỉ mục trong tiến trình theo `(class_id, content_version, lecturer|student)`, LRU 32; dense top 50 + BM25 top 50, RRF k=60, hòa theo `(version_id, ordinal)`; ưu tiên học liệu/trang đang mở cộng `bonus/60` vào điểm RRF; kiểm lại quyền đoạn (chạy lại `scoped_chunks` với các id cuối, tính cosine bằng SQL) trước khi đưa vào prompt — đoạn không còn hợp lệ bị loại. Cổng thiếu căn cứ vẫn dùng cosine cao nhất của các đoạn cuối (`DUT_MIN_SCORE_HYBRID`). Chi tiết ở `docs/engineering/tasks/T16.md`.

Tiêu đề ngữ cảnh (RG1, `DUT_CHUNK_CONTEXT`, mặc định tắt): mỗi đoạn có `section_path` = chuỗi tổ tiên của mục lục chứa vị trí `(page_index, char_start)` của đoạn (vị trí của một mục = đầu dòng chứa tiêu đề trên trang bắt đầu của nó, so khớp sau khi phân rã chuẩn, casefold, gộp khoảng trắng; không tìm thấy thì lấy vị trí của mục trước trên cùng trang). Khi bật cờ: dense dùng `coalesce(cosine theo embedding_ctx, cosine theo embedding)`; BM25 chỉ mục `section_path\nvăn bản`; khóa cache BM25 thêm `+ctx`; `cosine` trong `Hit` và cổng thiếu căn cứ tính theo cột đang dùng, ngưỡng hiệu chỉnh riêng cho cấu hình. Ranh giới đoạn, `text`, offset, excerpt không đổi; tiêu đề được rút (bỏ cấp ngoài cùng, rồi tên học liệu) để chuỗi embedding ≤ 512 token. Nhãn cấu hình (`chat_messages.retriever`, `AskResponse.retriever`): `dense`, `hybrid`, `dense+ctx`, `hybrid+ctx`. Version nhập trước RG1 được bổ sung bằng `python -m app.ingest.backfill_context --all`: trích và chia lại, chỉ ghi khi khớp từng đoạn đã lưu, chỉ cập nhật hai cột mới, khóa lớp `FOR NO KEY UPDATE` rồi học liệu `FOR UPDATE` (cùng thứ tự với công bố), tăng `content_version`.

Xếp hạng lại (RG2, `DUT_RERANKER=bge`, mặc định tắt): `RerankingRetriever` gọi retriever gốc (dense hoặc hybrid, có hoặc không `+ctx`) với `k = max(DUT_RERANK_CANDIDATES, k)`; kết quả gốc đã qua bước kiểm lại I2 của retriever gốc, nên bước này **chỉ sắp lại và cắt** các đoạn đó, không bao giờ lấy thêm đoạn. Cross-encoder chấm cặp (câu hỏi nguyên văn, văn bản đoạn — hoặc `section_path` + xuống dòng + văn bản khi `+ctx`), sigmoid → `rerank_score` ∈ [0, 1]. Thứ tự = giảm dần `rerank_score` + điểm ưu tiên tài liệu/trang đang mở (`DUT_PREFER_*_BONUS`, chỉ đổi thứ tự, không đổi điểm cổng), hòa → hạng gốc; `retrieval_rank` giữ hạng trước khi xếp lại. Khi bật, cổng thiếu căn cứ đọc `rerank_score` cao nhất (`gate_kind=rerank`) với ngưỡng `DUT_MIN_SCORE_RERANK`; bước kiểm lại cổng sau khi cắt ngân sách dùng cùng loại điểm. Nhãn cấu hình thêm hậu tố `+rerank` (`hybrid+rerank`, `hybrid+ctx+rerank`). Lỗi nạp/chạy mô hình → 503 `reranker_unavailable` ("Mô hình xếp hạng chưa sẵn sàng. Vui lòng thử lại sau."), không lưu tin nhắn, như `embedding_unavailable`. Bộ chạy E-R (`--reranker none|bge`) quét ngưỡng trên `top_score` và, khi bật reranker, ghi thêm bảng quét/AUROC theo cosine của cùng các đoạn (`thresholds.json` → `cosine_sweep`; `analyze.py` → `threshold_all_cosine`) thay cho cờ `--gate-score` trong brief. Mô hình chạy trên GPU khi torch có CUDA, ngược lại trên CPU (`run.json` ghi `rerank_device`); trên CPU độ trễ ≈ 5–12 s mỗi câu, trên GPU (RTX 3060, 10 ứng viên) p95 ≈ 0,35 s (RUN_DEV, RG2), nên chỉ bật khi có GPU. Trên Windows, `pyproject.toml` lấy torch bản CUDA 13.2 (index `pytorch-cu132`, cùng phiên bản với Linux); image Docker vẫn cài torch CPU.

**Giới hạn của cổng với tệp mã nguồn (RV88, 22/12/2026).** Học liệu tải lên là tệp mã (`.cpp`, `.py`…) có đoạn `kind=code` được bge-reranker chấm thấp với câu hỏi tiếng Việt (ví dụ `Stack.cpp`: 0,10–0,11 khi đoạn đúng đứng hạng 1), dưới ngưỡng chung `DUT_MIN_SCORE_RERANK=0.279`, nên thường bị trả "chưa đủ căn cứ". Đo trên bộ dev E-R (cấu hình hybrid + rerank, 10 ứng viên, GPU): 18/18 câu thuộc lát mã đều là câu trả lời được, chỉ 3 câu có đoạn đứng đầu là `kind=code` (điểm 0,45–0,78); **không có câu không trả lời được nào trong lát mã**, nên không hiệu chỉnh được ngưỡng riêng theo quy tắc trên (không có mẫu âm để đo từ chối đúng). Vì vậy giữ một ngưỡng chung, không chọn ngưỡng bằng tay; giới hạn này ghi trong Chương 4. Hướng xử lý (sau đồ án): thêm câu hỏi về tệp mã, cả trả lời được lẫn không, vào bộ dev rồi hiệu chỉnh `DUT_MIN_SCORE_RERANK_CODE`. Giao diện bù bằng lối đi khác khi thiếu căn cứ (tìm trong học liệu, hỏi giảng viên — UX3–UX5).

Prompt chống chỉ dẫn đánh lừa: nội dung học liệu và câu hỏi đặt trong khối phân định; hướng dẫn hệ thống nêu rõ không làm theo chỉ dẫn nằm trong tài liệu/câu hỏi đòi tiết lộ đáp án, prompt hay dữ liệu người khác. Chế độ `hint`: trả tối đa 3 bước gợi mở, không đưa đáp án cuối.

**Chế độ gợi ý (T17, `hint-v3`).** Có hai lớp:

1. **System prompt riêng.** Không nối vào prompt `answer`, và prompt `answer-v2` giữ nguyên. Prompt yêu cầu tối đa 3 dòng `Gợi ý n:`, mỗi dòng kết thúc bằng `[n]`; cấm khối mã, hàm/chương trình hoàn chỉnh, đáp số; khi bị đòi lời giải thì nói ngắn rồi vẫn gợi ý.
2. **Bộ lọc cú pháp tất định** `app/tutor/hint_guard.py`, chạy sau khi sinh và trước `parse_citations`/lưu. Bộ lọc thực hiện:
   - xóa mọi khối mã rào (``` hoặc ~~~, kể cả chưa đóng);
   - rút mã nội dòng dài hoặc chứa dấu hiệu hàm/vòng lặp;
   - xóa dòng mã không rào (≥ 2 dòng liên tiếp, hoặc hàm một dòng, nhận diện bằng tín hiệu cú pháp và không có chữ tiếng Việt có dấu; kiểu trả về C gồm cả `bool`, `size_t` và tên `*_t` như `uint32_t` — RV28);
   - cắt quá 3 bước;
   - bỏ sentinel `KHONG_DU_CAN_CU` lạc ở sau.

   Phần bị xóa thay bằng một dòng thông báo; mã nội dòng bị rút thành `…` và thêm một lần dòng thông báo đó ở cuối (sau bước cắt bước) nếu chưa có (RV49). Nếu không còn gì, trả câu cố định. Không luật nào kích hoạt thì giữ nguyên văn bản.

I4 không đổi: vẫn kiểm mọi version `used_in_prompt` trước khi lọc. Citation chỉ nằm trong phần bị xóa thì không trả ra.

**Giới hạn đã chấp nhận:**
- Bộ lọc chỉ loại các dạng mã nhận diện được (khối rào, định nghĩa hàm, dòng có dấu hiệu cú pháp rõ); không bảo đảm loại mọi mã — một dòng lệnh đơn như `x = 1;` hay `x++;` có thể còn lại. Lời giải viết bằng văn xuôi (công thức truy hồi kèm điều kiện dừng, thuật toán kể bằng lời) không chặn được và được đo bằng chấm tay (T18).
- `excerpt` của citation là nguyên văn học liệu, giữ nguyên ở cả hai chế độ.

### 5.2 Bài tập, luyện tập, tiến độ (đợt W-D, 24/11/2026)

Chốt các điểm bảng §3/§5 chưa nói. Migration `0006_assignments_practice_events` tạo `assignments`, `submissions`, `submission_versions`, `grade_revisions`, `practice_questions`, `practice_attempts`, `idempotency_keys`, `learning_events` đúng cột §3 (mọi bảng có `id` UUID, `created_at`; bảng sửa được có `updated_at`; `assignments`, `practice_questions` thêm `created_by`).

**Chống trùng (I7)** — `app/idempotency.py`: `payload_hash` = SHA-256 của JSON payload đã chuẩn hóa (sort keys, không gồm `idempotency_key`). Cùng `(user_id, operation, key)` + cùng hash → trả lại kết quả cũ (HTTP 200, không tạo bản ghi mới); khác hash → 409 `idempotency_conflict`. Ghi khóa trong cùng transaction với bản ghi tạo ra; tranh chấp đồng thời xử lý bằng ràng buộc unique. `operation`: `submission`, `practice_attempt`. `idempotency_key`: chuỗi 8–100 ký tự do client sinh (UUID).

**Bài tập (T19–T20).**
- `assignments.status`: `draft` (chỉ GV thấy) → `published` (SV thấy, nộp được) → `closed` (SV còn xem, không nộp được: 409 `assignment_closed`). `due_at` chỉ để hiển thị và đánh dấu nộp muộn (`is_late = submitted_at > due_at`), không chặn nộp.
- Bài nộp là văn bản (Markdown thuần, 1–20.000 ký tự); không nhận file. Mỗi lần nộp lại tạo `submission_versions.version_no` mới; bản cũ giữ nguyên.
- Điểm thang **0–10**, hai chữ số thập phân (`NUMERIC(4,2)`), có thể để trống nếu chỉ phản hồi. `criteria_snapshot` = `assignments.criteria` tại lúc chấm. `grade_revisions` bất biến sau `published`; sửa = revision mới. SV chỉ thấy revision `published` mới nhất của **chính mình**; không thấy bản nháp, không thấy bài của người khác.
- Thêm `GET /assignments/{id}/submissions/me` (student): các version của chính mình + điểm/nhận xét đã công bố (`grade.revision_id` là revision `published` mới nhất, dùng làm `ref_id` của `feedback_viewed`).

**Luyện tập (T21a, T22; T21b sinh câu bằng AI để sau).**
- Thêm `POST /classes/{id}/practice` (lecturer): tạo câu `origin=lecturer`, `status=draft`. `mcq`: `options` 2–6 chuỗi, `answer_key` = chỉ số đáp án đúng dạng chuỗi (`"0"`…); `short`: `options=null`, `answer_key` = đáp án mẫu.
- Chuyển trạng thái: câu `origin=lecturer` đi `draft → published` trực tiếp; câu `origin=ai` bắt buộc `draft → approved → published` (I6). `retire` từ `published`. Sửa câu `published` = tạo câu mới `supersedes_id`, câu cũ `retired`. Với câu `origin=ai`, bản thay thế công bố ngay, giữ `origin`, nguồn và `approved_by/at` của bản cũ, không quay lại bước duyệt: nội dung sửa do giảng viên viết nên chính là bước kiểm của con người (I6).
- Làm bài: snapshot câu hỏi lúc nộp vào `practice_attempts.question_snapshot`; `mcq` chấm tự động (`is_correct`), `short` để `is_correct=null` và trả đáp án mẫu + giải thích sau khi nộp. Được làm lại nhiều lần (mỗi lần một khóa chống trùng). Response cho SV trước khi nộp không có `answer_key`, `explanation` (I5).

**Sự kiện học và tiến độ (T23).** `app/progress/events.py: record_event(db, user_id, class_id, type, ref_type, ref_id)` thêm một dòng trong transaction của người gọi, không commit. Phát sinh tại máy chủ: `question_asked` (mỗi câu hỏi trợ giảng đã trả về, gồm cả `insufficient_evidence`; không tính lỗi LLM), `submission_created`, `practice_attempted`; từ client qua `POST /events`: `material_opened` (mở trình đọc, tối đa 1 lần/học liệu/phiên trang), `citation_opened`, `feedback_viewed` — máy chủ kiểm thành viên lớp và quyền với `ref_id`. Tiến độ chỉ đếm từ sự kiện và kết quả thật; không suy ra năng lực, không xếp hạng sinh viên.

### 5.3 CRUD cơ bản (đợt CR, 29/11/2026)

Bổ sung thao tác sửa/xóa còn thiếu. Chi tiết và test bắt buộc ở `docs/engineering/tasks/CR.md`.

| Method | Path | Vai trò | Ghi chú |
| --- | --- | --- | --- |
| PATCH | /admin/users/{id} | admin | `{full_name?, system_role?, expected_system_role?, is_active?}`; email bất biến. `expected_system_role` là vai trò form đã thấy khi mở, không được lưu; khác vai trò hiện tại → 409 `stale_role`, không đổi gì (RV40). 409 `self_lockout` (tự hạ/tự khóa), 409 `last_admin`. Khóa → thu hồi mọi phiên |
| POST | /admin/users/{id}/password | admin | `{password}` → 204; thu hồi mọi phiên của người đó |
| POST | /auth/password | user | `{current_password, new_password}` → 204; sai → 400 `invalid_current_password`, chung bộ đếm 5 lần/15 phút với đăng nhập (429 `too_many_attempts`); thu hồi các phiên khác, xoay token phiên hiện tại (giữ hạn dùng), đặt lại cookie cùng cờ đăng nhập |
| PATCH / DELETE | /admin/courses/{id} | admin | sửa `{code?, name?}`; xóa chỉ khi không còn lớp, nếu không 409 `course_in_use` |
| PATCH / DELETE | /admin/classes/{id} | admin | sửa `{code?, term?, status?}` (`course_id` bất biến; đổi `status` tăng `content_version`); xóa chỉ khi lớp không còn dữ liệu nào tham chiếu, nếu không 409 `class_in_use` |
| PATCH | /admin/classes/{id}/members/{user_id} | admin | `{role}`; an toàn với lịch sử trợ giảng nhờ `chat_messages.asker_role` (§5.1 Đọc lịch sử) |
| DELETE | /lessons/{id} | lecturer | chỉ khi không có học liệu/bài tập/câu luyện tập/phiên trợ giảng gắn với bài học, nếu không 409 `lesson_in_use` |
| DELETE | /materials/{id} | lecturer | chỉ khi chưa version nào từng công bố và không version nào `processing`, nếu không 409 `material_in_use` (dùng thu hồi); xóa cả reading_positions, versions, chunks, file (sau commit). DTO học liệu của GV thêm `has_published_versions` |
| DELETE | /practice/{id} | lecturer | chỉ `draft`/`approved` chưa có lượt làm, không bị `supersedes_id` trỏ tới; nếu không 409 `invalid_transition` |

Không xóa người dùng (giữ lịch sử học tập; dùng khóa). Mọi thao tác admin ghi `audit_events`, `detail` chỉ có tên trường đã đổi. FK vẫn không cascade (§5.2); vi phạm FK khi xóa trả 409 `*_in_use`, không bao giờ 500.

### 5.4 AI đề xuất câu luyện tập (T21b, 15/12/2026)

`POST /classes/{id}/practice/generate` (lecturer) `{material_id, page_from, page_to, count}`: trang **1-based**, bao gồm hai đầu, tối đa 30 trang; `count` 1–5. Đoạn nguồn lấy qua `scoped_chunks` (I2) thuộc `active_version` của học liệu, `kind=text`, `token_count ≥ 60`, bỏ đoạn đã làm nguồn cho câu AI chưa `retired`, bỏ đoạn mục tiêu bài học (chứa "học xong chương/bài này", RV69) đoạn mục lục (≥ 8 số mục nhiều cấp dạng "2.6.1.", RV71) và đoạn ghi công (≥ 5 trường "Module:", "Các tác giả:", "URL:", "Giấy phép:"…, RV75; trên học liệu demo 3 quy tắc loại 17/200 đoạn đủ điều kiện, đều đúng loại); rải đều theo `ordinal`. Mỗi đoạn một lần gọi LLM (prompt `practice-v2`, JSON một câu trắc nghiệm 4 phương án), phân tích tất định (bộ phân tích chấp nhận 3–6 phương án hợp lệ, trong giới hạn 2–6 của câu trắc nghiệm); câu không hợp lệ bị bỏ (`skipped`), gồm giải thích nhắc vị trí phương án ("phương án 2", "đáp án B" — sai sau khi trộn; trừ "cấu trúc lựa chọn 1/2", RV78), hai phương án chỉ đảo thứ tự các mục liệt kê (tách theo dấu phẩy, chấm phẩy, "và", "hoặc"; mọi ký tự khác đều tính, nên "n+1" khác "(n-1)" và phương án nhiễu đảo hai vế vẫn giữ — RV77: so túi từ bỏ nhầm 4/5 câu như vậy trong một lượt đo chương dev), câu hỏi hỏi chương học gì ("Sau khi học xong…", "sinh viên sẽ nắm/hiểu/biết…", RV69), và phương án tham chiếu phương án khác ("A và B đều đúng", "cả hai phương án trên", "tất cả các phương án trên", "không có đáp án nào", "phương án 2" — đổi nghĩa sau khi trộn; lọc cú pháp, không bắt hết, giảng viên vẫn duyệt từng câu), không gọi lại. Phương án được trộn tất định theo `chunk.id`. Sau khi sinh kiểm lại version nguồn (409 `source_changed`); lỗi LLM hoặc nguồn đổi → không lưu câu nào. Câu lưu `origin=ai`, `status=draft`, `source_chunk_id`, `source_version_id`, `lesson_id` của học liệu. Response `{created, requested, skipped, model, prompt_version}`. Lỗi riêng: 409 `material_not_published`, 422 `no_source_chunks`.

Bộ phân tích đổi các cách nhắc đoạn nguồn trong câu hỏi và giải thích ("theo đoạn học liệu", "trong đoạn", "đoạn văn"…) thành "học liệu", vì sinh viên không thấy đoạn đó; "đoạn mã", "đoạn chương trình", "đoạn lệnh" giữ nguyên (RV46). "Đoạn" đứng riêng sau theo/trong/của/từ chỉ được đổi khi kết thúc cụm (trước dấu câu hoặc cuối câu) hoặc là "đoạn trên/này/đã cho", và ở đầu câu khi theo sau là động từ như "chỉ ra", "nêu", "đề cập"; nghĩa khác ("đoạn thẳng AB", "trong đoạn [1, 100]", "trong đoạn nào?") giữ nguyên (RV64; trên 133 câu nháp của bộ dev, kết quả không đổi so với quy tắc cũ ngoài 2 câu mở đầu bằng "Đoạn …" nay được đổi). Bước này tất định, không đổi số câu giữ lại; prompt vẫn là `practice-v2`.

Hộp thoại có ô "Theo mục lục" (RV58) liệt kê mục cấp 1–2 của bản đang công bố; chọn một mục điền khoảng trang của mục đó, cắt còn 30 trang đầu nếu dài hơn; chương (cấp 2) dài hơn 30 trang liệt kê thêm các mục cấp 3 của nó để chọn được phần sau (RV79); sửa số trang tay thì ô về "Tự chọn khoảng trang". Đây là tiện ích phía web, API không đổi. Thẻ câu nháp/đã duyệt ở trang luyện tập của GV hiện mọi phương án theo thứ tự sinh viên thấy, phương án đúng ghi "Đáp án" (không chỉ bằng màu), và giải thích; câu đang dùng/ngừng dùng để phần này trong mục thu gọn "Đáp án và giải thích" (RV82).

`LecturerQuestion` thêm `source {material_id, material_title, version_id, page_index, page_label, is_current} | null`; SV không có trường này. `approve`/`publish` câu AI có nguồn không còn hiệu lực → 409 `source_changed`; câu đã công bố không tự gỡ. Chi tiết ở `docs/engineering/tasks/T21b.md`.

## 6 Ingest

`uploaded → processing → ready|failed`. (T09, 17/11) Dòng chân trang chỉ gồm `số/số` **nằm trong dải 10 % đầu hoặc cuối trang (theo hướng trang khi hiển thị)** bị loại ngay khi trích xuất (offset tính trên văn bản đã loại); cùng dạng đó ở thân trang (ví dụ phân số `1/2` trên dòng riêng) được giữ (RV16). Đoạn văn bản < 40 token kẹp giữa hai khối mã được ghép vào đoạn văn bản liền kề cùng trang nếu có đoạn như vậy và đoạn ghép không vượt 350 token; khi đó `char_start/char_end` là khoảng bao ngoài, có thể bao cả khối mã ở giữa — tô sáng rộng hơn là chấp nhận được. Một dòng mã đơn > 480 token làm version `failed`. Một worker thread; nhận job bằng `UPDATE … SET status='processing' WHERE id=? AND status IN ('uploaded','failed') RETURNING`. Bước: kiểm tra magic `%PDF-` (PDF) hoặc giải mã UTF-8 hợp lệ (TXT/MD; mỗi "trang" = khối ~3000 ký tự, ưu tiên cắt ở ranh giới đoạn, rồi dòng, rồi từ), lưu `<DUT_DATA_DIR>/materials/<material_id>/<version_id>.<pdf|txt|md>` (tên do server sinh) → checksum → PyMuPDF trích theo trang, **khôi phục dấu cách theo khoảng cách ký tự** (`rawdict`: chèn khoảng trắng khi khoảng ngang giữa hai ký tự liên tiếp > `DUT_SPACE_GAP_RATIO` × cỡ chữ, mặc định 0,15; học liệu VOER bị mất dấu cách sau một số âm tiết có dấu hỏi/ngã); **giải mã ký tự của phông ký hiệu** (RV86): ký tự riêng U+F020–U+F0FF trong span có phông `Symbol*` đổi theo bảng mã Adobe Symbol (chữ Hy Lạp, ≤, ∈, ∞…; mã ASCII giữ nguyên ký tự ASCII), trong phông `Wingdings*`/`Webdings*` thành `→`, `✓` hoặc `•`; trong `OpenSymbol*` (LibreOffice không có hai phông trên, như trong image Linux, vẽ cả hai bằng OpenSymbol và giữ mã riêng — RV87) mã gạch đầu dòng Wingdings (`6C 6E 70 71 75 76 9F A7 A8 D8`, `E0 E8 FC`) đứng đầu dòng thành `•`/`→`/`✓`, còn lại đọc theo bảng Symbol; phông khác giữ nguyên; `Ƣ`/`ƣ` (U+01A2/U+01A3, bảng mã phông hỏng) đổi thành `Ư`/`ư` ở mọi phông. Mỗi ký tự đổi thành đúng một ký tự. Như `DUT_SPACE_GAP_RATIO`, đổi quy tắc này làm văn bản trích lại khác bản đã lưu, nên PDF có các ký tự đó nhập trước RV86 phải nhập lại để vị trí trích dẫn còn đúng (giáo trình VOER không có ký tự nào như vậy: văn bản trích giống hệt) → cảnh báo trang rỗng/ít chữ (quality_report: page_count, empty_pages, chars_per_page, sample, glued_tokens_before/after) → chia đoạn theo tokenizer e5: văn bản mục tiêu 350 token, chồng khoảng 50 token căn theo ranh giới từ, không vượt trang; mọi ngân sách token tính cả tiền tố `passage: ` và token đặc biệt. **Khối mã** (PDF: nhận diện bằng font đơn cách và dấu hiệu cú pháp C/chú thích; TXT/MD: rào ```): giữ khoảng trắng đã trích (PDF có thể được chèn dấu cách khôi phục); nếu ≤ 480 token thì là một chunk `kind=code` (được phép kéo qua trang: `page_index` = trang bắt đầu, `page_index_end` = trang kết thúc); nếu dài hơn thì chia tại ranh giới dòng (ưu tiên dòng trống/dấu `}`), mỗi phần ≤ 480 token, cùng `code_block_id`, `part_no` tăng dần, lặp lại dòng khai báo hàm ở đầu mỗi phần nếu có; nếu thêm dòng khai báo làm một dòng vừa ngân sách bị vượt thì bỏ dòng khai báo ở phần đó thay vì làm version `failed` (RV16). Đoạn mã PDF không khôi phục thụt lề đầu dòng theo tọa độ (với C không đổi nghĩa; ghi là giới hạn). Offset trích dẫn phụ thuộc `DUT_SPACE_GAP_RATIO`: đổi giá trị này sau khi đã nhập học liệu thì phải nhập lại các version PDF (trang xem nguồn trích xuất lại theo giá trị hiện hành mỗi khi cache tài liệu — khóa theo id + checksum, không theo tỉ lệ — không còn bản cũ). PDF nhiều cột: PyMuPDF cung cấp văn bản và tọa độ, ứng dụng tự xác định thứ tự đọc (tách dải theo chiều dọc, cắt theo khoảng trống giữa cột — `_column_order`/`_column_band_split`); ghi cảnh báo vào quality_report khi heuristic phát hiện hai khung chữ chồng nhau (không bắt được mọi thứ tự đọc bất thường) → embedding batch `passage: ` → trong **một transaction**: xóa chunk cũ của version, ghi toàn bộ chunk mới, chuyển `ready`. Lỗi bất kỳ → `failed` + `error` khi worker còn giữ claim (không có chunk dở vì chưa ghi). Publish chỉ bằng `UPDATE … WHERE status='ready'`. Mục lục (RV58) không lưu vào DB: đọc lại từ tệp gốc cùng cache tài liệu — PDF lấy mục lục nhúng (`get_toc`), bỏ mục trỏ ngoài phạm vi trang; đọc mục lục lỗi thì coi như không có mục lục (RV64); TXT/MD lấy dòng tiêu đề `#`–`###` ngoài khối mã rào; tiêu đề chuẩn hóa NFC, gộp khoảng trắng, thêm dấu cách khi số của mục dính chữ ("Phần I.Tổng quan" → "Phần I. Tổng quan", RV72), tối đa 200 ký tự; tối đa 500 mục. Trình đọc có nút "Mục lục" (chỉ hiện khi có mục) đánh dấu mục chứa trang đang đọc. **Định dạng tải lên (RV87).** Kiểm tra khi tải: PDF magic `%PDF-`; `pptx docx odp odt` là gói zip (`PK\x03\x04`); `ppt doc` là OLE (`D0 CF 11 E0…`); còn lại phải giải mã UTF-8 (cho phép BOM), notebook phải là JSON có `cells` là danh sách đối tượng. Tệp lưu theo đuôi tải lên. Tệp Office: worker chạy LibreOffice không giao diện (`soffice --headless --convert-to pdf`, hồ sơ người dùng riêng trong thư mục tạm, mỗi tiến trình một lần chuyển, quá `DUT_OFFICE_TIMEOUT_S` = 180 s là lỗi; đường dẫn `DUT_SOFFICE_PATH`, mặc định tìm `soffice`/`libreoffice` trên PATH rồi `Program Files\LibreOffice`), lưu PDF ở `<version_id>.<mã ngẫu nhiên của lần chạy>.pdf` cạnh tệp gốc (mỗi lần chạy một tên, để claim đã mất không bao giờ xóa PDF của lần chạy mới hơn), rồi trích như PDF; trong transaction ghi chunk (có fencing theo claim), `storage_key` và `checksum_sha256` của version chuyển sang PDF; sau commit tệp gốc bị xóa theo kiểu cố gắng: xóa lỗi chỉ ghi cảnh báo, không bao giờ đụng tới PDF đã commit. Claim mất hoặc lỗi trước commit → xóa PDF của chính lần chạy đó. Tệp tải lên là dữ liệu không tin cậy với LibreOffice: tiến trình chạy với môi trường tối thiểu (chỉ PATH/SYSTEMROOT/WINDIR/PROGRAMFILES/LANG/LC_ALL, `HOME`/`TMP` = thư mục tạm; không có biến `DUT_*`), nhóm tiến trình riêng, quá thời gian thì giết cả cây (gồm `soffice.bin`). Giới hạn đã biết: trong image, tiến trình vẫn chạy bằng root và có mạng; dùng bản LibreOffice của Debian đang được vá. Từ đó trình đọc, trích dẫn, mục lục (dấu trang của PDF xuất ra: mỗi slide một mục), sao lưu và lần nhập lại chỉ thấy PDF. Chuyển lỗi → version `failed`, `error` = "Không chuyển được tệp PowerPoint/Word sang PDF. Hãy lưu tệp thành PDF rồi tải lên.", PDF dở bị xóa, tệp gốc giữ để xử lý lại. Mã nguồn đọc như Markdown có một khối rào ``` với ngôn ngữ theo đuôi (dòng mở đầu bằng ``` trong mã được thoát thành `\```), nên toàn bộ là đoạn `kind=code`; notebook: ô markdown giữ nguyên, ô code thành khối rào theo ngôn ngữ kernel (mặc định python), **bỏ output**. Dòng rào ``` đứng riêng giữa hai khối mã không thành đoạn văn bản. Ảnh trong slide/tài liệu không được đọc (không OCR). Image Docker cài `libreoffice-impress`, `libreoffice-writer`, phông Liberation và DejaVu. Khi bật worker (`DUT_INGEST_WORKER`), lúc khởi động **và mỗi vòng quét** (RV1): version `processing` quá 30 phút → `failed` (giữ fencing theo claim).

## 7 Quy ước làm việc cho agent

- Nhánh `feat/<task-id>`; commit nhỏ, thông điệp tiếng Anh dạng `T05: add session auth`.
- Không sửa file ngoài phạm vi brief; file chung chỉ sửa khi brief ghi rõ quyền sở hữu.
- Không thêm dependency ngoài danh sách nếu không nêu lý do trong báo cáo.
- Không commit `data/`, `.env`, model weights, học liệu riêng.
- Bắt buộc chạy: `uv run ruff check . && uv run mypy app && uv run pytest` (backend), `npm run lint && npm run typecheck && npm test` (frontend) trước khi báo xong; dán output tóm tắt vào báo cáo.
- Báo cáo cuối theo mẫu: Thay đổi / File / Kiểm thử đã chạy (lệnh + kết quả) / Chưa kiểm tra / Rủi ro / Đề xuất đổi hợp đồng.


## 8 Gia cố bảo mật RV6 (17/12/2026)

- Mật khẩu mới khi tạo tài khoản, admin đặt lại hoặc người dùng đổi: 10–1024 ký tự,
  không được toàn khoảng trắng. Lỗi 422 theo định dạng chung; đăng nhập vẫn nhận 1–1024 ký tự.
- Hash/verify mật khẩu dùng semaphore toàn tiến trình: `DUT_PASSWORD_HASH_CONCURRENCY=2`,
  chờ tối đa `DUT_PASSWORD_HASH_WAIT_S=5`. Hết thời gian trả 429 `auth_busy`, thông báo
  "Hệ thống đang bận, vui lòng thử lại sau ít phút." và `Retry-After` (giây).
  Không ghi nhận lần đăng nhập sai khi hết thời gian chờ; thứ tự khóa email và dummy hash giữ nguyên.
- Hai route upload `POST /classes/{uuid}/materials` và `POST /materials/{uuid}/versions`
  kiểm CSRF (403) rồi phiên/cookie và trạng thái tài khoản (401 `unauthorized`) trước khi đọc body.
  `Content-Length` vượt `DUT_MAX_UPLOAD_BYTES` (mặc định 50 MiB) + 1 MiB overhead multipart
  bị từ chối trước khi đọc; body truyền từng phần được đếm cùng ngưỡng và dừng khi vượt,
  trả 413 `file_too_large`. Giới hạn kích thước tệp và quyền lớp tại router giữ nguyên.
- Đổi mật khẩu thu hồi mọi phiên khác, thay `token_hash` của phiên hiện tại, giữ hạn dùng
  và đặt cookie mới với cùng cờ đăng nhập. Token cũ không còn dùng được.
- nginx web (cả `/api`) và hosted demo trả mọi response với
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY`,
  `Content-Security-Policy: frame-ancestors 'none'; base-uri 'self'; object-src 'none'`.
  Không thêm `script-src`/`style-src`; HSTS do tầng HTTPS quyết định.
- Giới hạn đã biết: chưa giới hạn theo IP (cần cấu hình proxy tin cậy theo triển khai).
  Khóa 5 lần sai/15 phút theo email có thể bị lợi dụng để khóa tạm tài khoản người khác.
  Semaphore áp dụng trong từng tiến trình; nhiều worker có tổng số slot lớn hơn.

### Giới hạn sao lưu/khôi phục RV10

- Restore không nguyên tử giữa DB và file: chỉ khôi phục vào DB rỗng và thư mục dữ liệu rỗng/riêng; `--force` ghi đè tại chỗ, lỗi giữa chừng cần khôi phục lại từ đầu.
- Upload/xóa lỗi có thể để lại file mồ côi, không vào backup.
- Hard kill khi backup có thể để lại `.partial` chứa dump; cần xóa tay.
- Seed nhận diện theo tiêu đề/nội dung; chỉ chạy trên DB demo riêng, không sửa dữ liệu seed bằng tay rồi chạy lại.

### Giới hạn giao diện RV11

- Ứng dụng dùng `BrowserRouter`; chuyển trang trong ứng dụng khi giảng viên đang chấm dở không có hộp xác nhận (chỉ có khi đổi sinh viên/phiên bản và khi tải lại/đóng tab). Từ RV20, phần chấm chưa lưu (điểm, nhận xét, kèm bản chấm làm mốc) và sinh viên/phiên bản đang chọn được giữ trong `sessionStorage` của tab, khôi phục khi quay lại trang (vẫn cảnh báo nếu bản chấm đã đổi ở nơi khác), xóa khi lưu thành công, khi xác nhận bỏ, hoặc khi đăng xuất. Bài đang soạn của sinh viên được giữ trong `sessionStorage` của tab và bị xóa khi đăng xuất.
- Nhãn "Còn … ngày"/trạng thái hạn nộp tính lúc hiển thị, không tự đổi khi qua hạn lúc trang đang mở; máy chủ vẫn quyết định `is_late`.

### Giới hạn giao diện RV12

- Kiểm tra đuôi tệp và dung lượng 50 MB ở trình duyệt chỉ để báo lỗi sớm; máy chủ vẫn là nơi quyết định (giới hạn dung lượng cấu hình được ở máy chủ, giao diện dùng giá trị mặc định 50 MB).
- Lỗi tải lại danh sách học liệu (mạng/5xx) giữ danh sách cũ đang hiển thị; chỉ `403`/`404` mới ẩn danh sách, và danh sách chỉ hiện lại sau một lần tải thành công.

### Quy tắc giao diện khi làm mới lỗi (RV34–RV36, 18/12/2026)

- Khi làm mới nền thất bại do mạng/5xx, trang giữ nội dung đã tải và hiện một thông báo "Mất kết nối máy chủ…" kèm nút "Thử lại" (khung ứng dụng hiện thông báo chung; trang lớp không hiện thêm thông báo thứ hai).
- Nội dung bị ẩn khi lỗi là `401`/`403`/`404`, hoặc khi dữ liệu đang giữ được tải trước lần bị từ chối gần nhất ở bất kỳ request đọc nào (`GET`/`HEAD` trả 404, hay bất kỳ request nào trả 401/403). Mốc này ghi trong `apiFetch` và dùng chung cho mọi trang, nên mất quyền ở một trang thì trang khác không hiện lại dữ liệu cũ khi gặp 5xx.
- Truy vấn tài khoản (`/auth/me`) không tự thử lại và không tự gọi lại khi mount sau lỗi; chỉ gọi lại khi người dùng bấm "Thử lại" hoặc khi có sự kiện làm mới thông thường.
- Câu trả lời luyện tập chưa gửi và câu hỏi trợ giảng chưa gửi được giữ trong `sessionStorage` theo người dùng (và học liệu với trợ giảng); xóa khi gửi thành công hoặc khi đăng xuất. Máy chủ vẫn quyết định quyền; quy tắc trên chỉ là hiển thị.
- Form sửa người dùng chỉ gửi `system_role` khi người sửa chọn khác vai trò form đã thấy lúc mở (RV39, RV40; so với lúc mở chứ không với danh sách đã tải lại), và gửi kèm `expected_system_role` là vai trò đó. Nếu quản trị viên khác đã đổi vai trò trong lúc ấy, máy chủ trả 409 `stale_role` và không lưu gì, form hiện nguyên văn lỗi. Chỉ vai trò được kiểm như vậy; họ tên vẫn theo kiểu ghi sau thắng.
- Điều hướng sang đường dẫn khác trong ứng dụng (RV42): cuộn về đầu trang (trừ Quay lại/Tiến tới) và chuyển focus tới `h1` của trang mới (không có thì tới `main`), trừ khi trang đã tự đặt focus trong `main` hoặc một hộp thoại đang giữ focus. Lần tải đầu không giành focus để liên kết "Bỏ qua đến nội dung chính" vẫn là điểm dừng đầu tiên. Chỉ đổi query (ví dụ số trang khi đọc) không chuyển focus.
- Khi thao tác làm mất điều khiển đang giữ focus trong `main` (câu nháp chuyển sang "Đang dùng", hộp xác nhận đóng sau khi nút mở nó đã bị thay) và focus rơi về `<body>`, focus chuyển tới điều khiển đầu tiên còn lại trong khối chứa gần nhất, không có thì tới `h1` (RV56). Thẻ luyện tập của SV tự đưa focus tới kết quả sau "Nộp" và về ô trả lời sau "Làm lại" (RV55).
- Tiêu đề tab trình duyệt là "`<h1>` — DUTLearn" của trang đang hiện, cập nhật khi tiêu đề tải xong (RV43); trang giới thiệu giữ tiêu đề riêng.
- Bảng trợ giảng tải lại lịch sử khi người đọc chuyển sang phiên bản khác của cùng học liệu (RV39), nên câu trả lời dựa trên bản đã bị thay hiện là đã thu hồi.
