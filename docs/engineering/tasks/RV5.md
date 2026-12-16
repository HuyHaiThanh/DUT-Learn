# RV5 — Sửa lỗi sau rà soát bổ sung (ingest, embedding, cache web, model)

Nguồn: Codex rà soát chỉ đọc ngày 17/12/2026 (các vùng RV4 chưa đọc). Tech Lead phân loại:

| Mục | Mức | Quyết định |
| --- | --- | --- |
| A. `_column_order` đệ quy theo từng dòng → `RecursionError` với trang PDF nhiều dòng | P2 | Sửa |
| B. Lỗi tải/chạy mô hình embedding khi hỏi trợ giảng → 500 | P2 | Sửa |
| C. Cache học liệu dùng chung khóa cho mọi vai trò; trang lớp vẫn hiện dữ liệu cũ khi tải lại lỗi | P2 | Sửa |
| D. Model SQLAlchemy thiếu CHECK/partial UNIQUE đã có trong migration | P3 | Sửa |
| Backfill `asker_role` ở migration 0007 dùng vai trò hiện tại | — | Không sửa: cài mới không có tin nhắn lúc migrate; CSDL hiện có chỉ là dữ liệu seed. Ghi giới hạn. |
| Job ingest treo chặn worker đơn luồng | — | Không sửa: ghi giới hạn (khởi động lại API chạy `recover_stale`). |

## A. Thứ tự cột PDF không đệ quy theo dòng

`services/api/app/ingest/extract.py` `_column_order`: hai nhánh bóc dải đầu/cuối (heading/footer trải rộng) gọi đệ quy với `by_y[1:]` / `by_y[:-1]`, độ sâu tăng tuyến tính theo số khối.

- Bóc các dải đầu/cuối bằng **vòng lặp** (giữ đúng điều kiện hiện tại), chỉ đệ quy cho phép cắt XY (chia hai phần thật).
- Kết quả thứ tự phải **giữ nguyên** với mọi test hiện có của `test_ingest*.py`.
- Test mới: trang tổng hợp ≥ 3.000 khối xếp dọc (mỗi khối trải rộng, như trang một cột dài) không ném `RecursionError` và giữ thứ tự từ trên xuống; thêm một ca 2 cột có heading trải rộng ở đầu và footer ở cuối, so với thứ tự mong đợi.

## B. Lỗi embedding khi hỏi → 503

- Định nghĩa lỗi miền `EmbeddingUnavailable` (trong `app/rag/embedder.py` hoặc module lỗi chung). `E5Embedder._model()` và `_encode()` bọc lỗi tải/chạy mô hình (mọi `Exception` trừ `ValueError` giới hạn token của passage) thành lỗi này; log exception phía máy chủ, không đưa nội dung exception vào response.
- `tutor/service.py` (hỏi), `practice/generate.py` (AI đề xuất câu) và mọi endpoint khác gọi `embed_query` trong request: trả **503** `embedding_unavailable`, thông báo "Mô hình tìm kiếm chưa sẵn sàng. Vui lòng thử lại sau." Không tạo `ChatSession`/tin nhắn rác khi lỗi xảy ra trước khi lưu (giữ hành vi hiện có của nhánh lỗi LLM: nếu nhánh LLM có lưu tin nhắn lỗi thì làm giống vậy, ghi rõ trong báo cáo).
- Ingest giữ nguyên: lỗi embedding → version `failed` với thông báo tiếng Việt (đã đúng); chỉ bảo đảm lỗi mới không làm đổi thông báo đó.
- Web: `503 embedding_unavailable` hiển thị như lỗi mô hình tạm thời (có nút thử lại nếu nhánh `llm_unavailable` đang có). Kiểm `apps/web/src` để map mã lỗi.
- Hợp đồng `docs/engineering/CONTRACT_V0.md`: thêm mã `embedding_unavailable` (503) vào bảng mã lỗi.
- Test: monkeypatch embedder ném `RuntimeError`/`OSError` → hỏi trả 503 đúng mã/thông báo, không có chuỗi exception trong body; AI đề xuất câu trả 503; test web cho thông báo.

## C. Cache học liệu theo vai trò

- `apps/web/src/features/materials.tsx`: khóa query danh sách học liệu của lớp phải gồm vai trò của người dùng trong lớp (hoặc id người dùng + vai trò). Giảng viên và sinh viên không dùng chung bản cache.
- `apps/web/src/pages/ClassPage.tsx` (và nơi khác render danh sách học liệu): khi query ở trạng thái lỗi 403/404 (mất quyền) thì không render `data` cũ; hiển thị trạng thái lỗi/không có quyền hiện có. Lỗi mạng tạm thời có thể giữ dữ liệu cũ nhưng phải hiện cảnh báo (theo mẫu hiện có nếu có; nếu không thì ẩn dữ liệu, đơn giản hơn).
- Khi `my classes`/chi tiết lớp trả vai trò khác vai trò đang cache → xóa (removeQueries) cache học liệu của lớp đó.
- Test Vitest: (1) cùng lớp, đổi vai trò lecturer → student: danh sách không còn học liệu `visibility=lecturers`; (2) refetch trả 403 → không render danh sách cũ. Cả hai phải thất bại với mã cũ.

## D. Model khớp migration

- `services/api/app/materials/models.py`: khai báo trong `__table_args__` các CHECK và partial UNIQUE index đúng tên, đúng biểu thức như migration 0003 (trạng thái version, một bản `published` mỗi material, `Chunk.kind`, khoảng trang). Không tạo migration mới; không đổi schema thật.
- Rà nhanh các model khác so với migration 0001–0008 (tên ràng buộc CHECK/UNIQUE/index); bổ sung chỗ thiếu tương tự.
- Test parity (chạy trên PostgreSQL thật): sau `alembic upgrade head`, chạy `alembic check` (hoặc `compare_metadata` của Alembic) → không có khác biệt; nếu Alembic không so được CHECK thì so tên ràng buộc CHECK/UNIQUE/index từ `pg_catalog` với `Base.metadata`.

## Ràng buộc chung

- Không đổi quyền/truy xuất ngoài các mục trên. Mã và commit tiếng Anh; thông báo người dùng tiếng Việt.
- Chạy được không cần DB: ruff, ruff format, mypy, pytest các test không cần DB, `npm run lint`, `npm run typecheck`, Vitest (nếu sandbox cho phép). Ghi rõ phần chưa chạy.
- Báo cáo: danh sách file đổi, test mới, lệnh đã chạy và kết quả, phần chưa kiểm.
