# RG1 — Tiêu đề ngữ cảnh cho đoạn học liệu (contextual chunk header)

- Nhánh `feat/RG1-chunk-context`, worktree `D:\Documents\DUT_LEARN\wt\RG1`, tạo từ `main`.
- Căn cứ: hợp đồng §3 (bảng `chunks`), §4 (I2), §5.1 (truy xuất, Hybrid T16, chỉ số E-R), §6 (ingest, mục lục RV58).
- Mục đích: cấu hình thực nghiệm bổ sung cho T24 (ablation, **không** thay phép so sánh chính dense và hybrid). Là việc **cắt đầu tiên** nếu chưa nghiệm thu xong tối 23/12.
- Có migration (0010). **Không thêm dependency.** Không đổi web, không đổi API công khai.

## Vấn đề

Đoạn 350 token bị tách khỏi chương/mục chứa nó: đoạn bắt đầu bằng "Khi đó…", "Hàm này…" không cho embedding và BM25 biết đang nói về con trỏ hay mảng. Trên bộ dev, mọi câu dense trả sai đều là câu diễn đạt lại (paraphrase), không trùng từ với thân đoạn. Mục lục đã trích được (RV58) nhưng chưa gắn vào đoạn.

Cách sửa: gắn đường dẫn mục lục vào đoạn **chỉ để tìm** (embedding và BM25). Văn bản đoạn, offset, ranh giới đoạn, excerpt trích dẫn giữ nguyên. Đây là bản tất định (không gọi LLM) của kỹ thuật contextual embedding.

## Thiết kế

### Dữ liệu (migration 0010)

- `chunks.section_path text NULL`: đường dẫn mục lục, các cấp nối bằng ` › `, ví dụ `Chương VII. Kiểu con trỏ › 3. Con trỏ và mảng`. `NULL` khi học liệu không có mục lục hoặc đoạn nằm trước mục đầu tiên.
- `chunks.embedding_ctx vector(384) NULL`: embedding của chuỗi có tiêu đề (dưới). Cột `embedding` cũ **giữ nguyên giá trị** (không ghi đè).
- Lý do dùng cột thứ hai: T24 phải chạy mọi cấu hình trên **cùng một CSDL và cùng tập đoạn**; ghi đè embedding sẽ làm cấu hình cũ không tái tạo được. Không đổi `id`/`ordinal` nên citation cũ vẫn hợp lệ.
- Không tạo index vector mới (truy vấn hiện là exact scan; 411 đoạn).
- Cập nhật model SQLAlchemy và test parity schema (RV14b) cùng lúc.

### Gán `section_path` (`app/ingest/context.py`, mới, hàm thuần)

`section_paths(document: Document, drafts: list[ChunkDraft]) -> list[str | None]`:
1. Mục lục chỉ có trang bắt đầu (`OutlineEntry.page_index`), không có offset. Với mỗi mục, tìm vị trí ký tự bắt đầu trên trang của nó: so tiêu đề đã chuẩn hóa (NFC, casefold, gộp khoảng trắng) với văn bản trang đã chuẩn hóa cùng cách. Tìm thấy → offset đó; không tìm thấy → offset 0 của trang.
2. Vị trí của đoạn = `(page_index, char_start)`. Mục hiện hành = mục cuối cùng có `(page_index, offset) ≤` vị trí của đoạn. Đường dẫn = chuỗi tổ tiên của mục đó theo `level` (mục cấp thấp hơn gần nhất đứng trước nó), từ cấp ngoài vào trong.
3. Đoạn `code` dùng cùng quy tắc theo trang bắt đầu.
4. Bỏ mục có tiêu đề rỗng sau chuẩn hóa. Mục lục có mục trỏ lùi trang (không đơn điệu) vẫn xử lý được: sắp theo `(page_index, offset)` ổn định, giữ thứ tự gốc khi hòa.

### Chuỗi để tìm

- Embedding: `passage: {material_title} › {section_path}\n{text}`; khi `section_path` là `NULL` thì `passage: {material_title}\n{text}`. `material_title` lấy từ học liệu lúc ingest.
- **Ngân sách token:** ranh giới đoạn **không đổi** (vẫn 350/480 token cho thân đoạn, để thực nghiệm chỉ đo tác dụng của tiêu đề). Tiêu đề bị rút để `count_tokens(chuỗi đầy đủ) ≤ 512`: bỏ dần cấp ngoài cùng của `section_path`, rồi bỏ `material_title`, rồi bỏ hẳn tiêu đề. Không bao giờ vượt 512 (giữ quy tắc embedding không mất dữ liệu).
- BM25 (khi bật cờ, dưới): văn bản chỉ mục = `{section_path}\n{text}` (không thêm tên học liệu, vì tên giống nhau trên mọi đoạn nên chỉ làm nhiễu độ dài).

### Cờ cấu hình

- `DUT_CHUNK_CONTEXT: bool = False` trong `Settings`.
- Bật: dense dùng `coalesce(embedding_ctx, embedding)`; BM25 dùng văn bản có tiêu đề; **khóa cache BM25 thêm thành phần cờ** để hai cấu hình không dùng chung chỉ mục.
- `cosine` trong `Hit` và cổng thiếu căn cứ khi bật cờ tính trên cột đang dùng. Ngưỡng hiệu chỉnh riêng cho mỗi cấu hình (§5.1, quy tắc không đổi).
- `RetrievalResult` thêm `chunk_context: bool`; `run.json` và `trace.jsonl` ghi giá trị này. Nhãn cấu hình lưu ở `chat_messages.retriever`: `dense`, `hybrid`, `dense+ctx`, `hybrid+ctx` (cột là `text`, không có ràng buộc giá trị). `AskResponse.retriever` là `str` nên web không đổi.
- Ngoài scope: không tạo enum cấu hình, không làm giao diện chọn cấu hình.

### Ingest và nhập lại

- `IngestWorker` tính `section_path` và **cả hai** embedding cho mọi version mới (gấp đôi thời gian embedding, ~10 s trên giáo trình 201 trang — chấp nhận).
- CLI `python -m app.ingest.backfill_context [--version-id UUID | --all-ready]`: với version `ready` hoặc `published`, trích lại tài liệu từ tệp gốc (kiểm checksum như worker), tái tạo các `ChunkDraft` và **kiểm từng đoạn khớp đoạn đã lưu** (`ordinal`, `page_index`, `char_start`, `char_end`, `text`); lệch bất kỳ đoạn nào → dừng, không ghi gì cho version đó, in mã lỗi (không in nội dung). Khớp → `UPDATE` `section_path`, `embedding_ctx` trong một transaction, khóa hàng `materials FOR UPDATE` theo thứ tự khóa hiện hành, rồi tăng `classes.content_version` để làm mới cache BM25.
- Không chạm `embedding`, `text`, offset, `id`. Không đổi trạng thái version.

### Prompt

Không đổi trong RG1 (`answer-v2`, `hint-v3` giữ nguyên) để thực nghiệm tách được tác dụng ở tầng truy xuất. Gợi ý thêm thuộc tính `muc` vào `<nguon>` ghi vào báo cáo, không làm.

## Phạm vi file

- `services/api/alembic/versions/0010_chunk_context.py` (mới), `app/materials/models.py`.
- `app/ingest/context.py` (mới), `app/ingest/worker.py`, `app/ingest/backfill_context.py` (mới).
- `app/rag/retriever.py` (chọn cột, văn bản BM25, khóa cache, `chunk_context` trong kết quả và `run.json`), `app/rag/bm25.py` (khóa cache).
- `app/config.py` (`chunk_context`), `app/tutor/service.py` (nhãn `retriever`).
- Test: `tests/test_chunk_context.py` (mới), cập nhật test parity schema.
- `docs/engineering/RUN_DEV.md`: cách chạy backfill và E-R với `DUT_CHUNK_CONTEXT=true`.
- `docs/engineering/CONTRACT_V0.md` **trong nhánh**: §3 hai cột mới; §5.1 thêm đoạn "Tiêu đề ngữ cảnh (RG1)"; §6 ingest tính hai embedding; ghi phiên bản v0.37.

Không sửa `app/rag/scope.py`, `app/tutor/prompt.py`, `app/tutor/citations.py`, web.

## Test bắt buộc

Thuần:
1. `section_paths`: hai mục cùng trang, đoạn trước và sau tiêu đề thứ hai nhận đường dẫn khác nhau; mục lồng 3 cấp cho đường dẫn đủ tổ tiên; không có mục lục → toàn `None`; đoạn trước mục đầu tiên → `None`; tiêu đề không tìm thấy trong văn bản trang → dùng offset 0.
2. Rút tiêu đề: đoạn mã 480 token với tiêu đề dài → chuỗi cuối ≤ 512 token (tokenizer giả), bỏ đúng thứ tự cấp ngoài → tên học liệu → toàn bộ.
3. `text`, offset, ranh giới đoạn của `chunk_document` giống hệt trước thay đổi trên fixture hiện có (so từng trường).

Với PostgreSQL:
4. **I2 giữ nguyên với cờ bật:** cùng bộ ca của `test_hybrid.py` (lớp khác, `visibility=lecturers` với SV, version `superseded`/`revoked`, lớp `closed`, không là thành viên) chạy lại với `DUT_CHUNK_CONTEXT=true` cho cả dense và hybrid — không đoạn nào lọt.
5. Cache: cùng lớp, cùng `content_version`, cờ khác → hai chỉ mục khác nhau (văn bản chỉ mục có/không có tiêu đề).
6. Backfill: version đã công bố có citation → sau backfill citation vẫn mở được (`/citations/{id}/open` 200), `embedding` không đổi từng giá trị, `embedding_ctx` khác `NULL`, `content_version` tăng. Đoạn lưu bị sửa tay trong test → backfill dừng, không ghi gì cho version đó.
7. `embedding_ctx` `NULL` (version cũ chưa backfill) với cờ bật → dùng `embedding`, không lỗi.
8. `/tutor/ask` (FakeLLM) với cờ bật: `retriever="hybrid+ctx"`, citation hợp lệ.

## Nghiệm thu (Claude, ngoài sandbox)

ruff, ruff format, mypy --strict, pytest đầy đủ trên DB thật, migration lên/xuống. Trên DB dev: backfill giáo trình VOER, rồi chạy E-R dev bốn cấu hình `dense`, `hybrid`, `dense+ctx`, `hybrid+ctx` (top-10, preference null), `analyze.py --compare` theo lát `wording` và `code`. Kiểm 5 đoạn ngẫu nhiên: `section_path` đúng với mục lục PDF. **Không** chạy trên tập test.

Không push, không merge.

## Báo cáo cuối

Thay đổi / File chính / Kiểm thử đã chạy (lệnh + kết quả thật) / Chưa kiểm tra / Rủi ro / Đề xuất đổi hợp đồng.
