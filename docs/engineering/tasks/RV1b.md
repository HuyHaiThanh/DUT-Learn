# RV1b — Sửa lỗi máy chủ sau review sâu (16/12/2026)

- Nhánh `feat/RV1b-backend`, worktree `D:\Documents\DUT_LEARN\wt\RV1b`, tạo từ `main`.
- Chạy song song với RV1f. RV1f chỉ sửa `apps/web`, `infra`, `deploy`, `scripts`, tài liệu và `app/ops`.
- Căn cứ: hợp đồng **v0.6** (`docs/engineering/CONTRACT_V0.md`):
  - §3 `chat_messages.source_version_ids`;
  - §5.1 "Đọc lịch sử", "Lưu câu trả lời", "Kiểm lại quyền sau khi chờ khóa";
  - quy tắc phục hồi ingest.
- Mọi mục dưới đây đều chạm quyền hoặc nguồn, nên **bắt buộc có test**. Test đồng thời chạy trên PostgreSQL thật, với hai session và một rào chặn (barrier) giống các test I4 hiện có trong `test_tutor.py`.

## Phạm vi file

- `services/api/alembic/versions/0008_chat_message_sources.py` (mới)
- `app/tutor/{models,service}.py`, `app/tutor/hint_guard.py`
- `app/practice/router.py` (và `service.py` nếu cần)
- `app/materials/publication.py`, `app/materials/router.py` hoặc `service.py` (đường đổi visibility, tải phiên bản)
- `app/admin/service.py`, `app/courses/*` (đường đóng lớp, sửa/xóa thành viên)
- `app/assignments/service.py` (chấm và công bố điểm: kiểm lại vai trò sau khi lấy khóa)
- `app/practice/generate.py` (đã kiểm lại vai trò; chỉ chỉnh nếu thiếu)
- `app/ingest/worker.py`
- `tests/`: `test_tutor.py`, `test_tutor_history_policy.py`, `test_practice.py`, `test_safety_es.py`, `test_hint_guard.py`, `test_ingest_worker.py`, `test_admin_crud.py`, `test_publish.py`; có thể thêm `test_rv1_races.py` mới
- `evals/safety/cases.json`, `evals/safety/CATALOG.md`: thêm ca E-S cho B1, B2 và B4

## B1 — Nguồn không được trích vẫn lộ qua lịch sử (P0)

- Migration 0008 thêm `chat_messages.source_version_ids UUID[] NOT NULL DEFAULT '{}'`; downgrade thì bỏ cột.
- Khi lưu tin assistant **có gọi LLM**, ghi tập version **distinct** của mọi đoạn có `used_in_prompt`, kể cả đoạn không được trích.
- `list_messages`:
  - tập cần còn hiệu lực = version của citation ∪ `source_version_ids`;
  - với sinh viên, nếu có version không còn hiệu lực → `source_withdrawn` (giữ nguyên quy tắc `asker_role`).
- Test bắt buộc:
  - câu trả lời trích nguồn A nhưng prompt có cả B → thu hồi B → lịch sử trả `source_withdrawn`;
  - câu trả lời 0 citation nhưng prompt có B → thu hồi B → `source_withdrawn`;
  - đổi B sang `visibility=lecturers` cũng cho kết quả như trên;
  - tin cũ có mảng rỗng → hành vi như trước.

## B2 — Thu hồi xen giữa lúc kiểm nguồn và lúc lưu (P0)

- Trong `ask`, ngay trước lần kiểm nguồn cuối cùng và trong **cùng transaction** sẽ ghi tin nhắn, khóa theo thứ tự cố định để tránh deadlock:
  - `classes` của lớp: `FOR SHARE`;
  - `class_members` của người hỏi: `FOR SHARE`;
  - `materials` của mọi version trong prompt: `FOR SHARE`, sắp theo id.
- Sau đó kiểm lại: lớp còn `open`; vai trò không đổi so với `asker_role`; mọi version còn hiệu lực theo `scoped_chunks`. Rồi ghi tin nhắn và commit. Không còn hợp lệ → 409 `source_changed`, không lưu câu trả lời.
- Phía ghi phải khóa `FOR UPDATE` đúng hàng. Đọc code và bổ sung nếu thiếu:
  - công bố, thu hồi, đổi visibility → `materials`;
  - đóng lớp → `classes`;
  - đổi vai trò, xóa thành viên → `class_members`.
- Không giữ khóa trong lúc gọi LLM. Chỉ khóa ở bước cuối, sau khi đã có kết quả từ LLM.
- Test (PostgreSQL, hai session): ask đã sinh xong và đã qua bước kiểm cuối, nhưng chưa commit; trong lúc đó session khác thu hồi, đổi visibility, đóng lớp hoặc xóa thành viên. Kết quả phải tuần tự hóa: hoặc ask commit trước rồi phía kia chạy, hoặc phía kia chạy trước và ask trả 409. **Không** được có trường hợp ask trả 200 và lưu dữ liệu từ nguồn đã bị rút. Dùng `lock_timeout` để test không treo.

## B3 — Bị hạ quyền trong lúc chờ khóa vẫn ghi được (P0)

- Thêm helper dùng chung, ví dụ `app/deps.py::recheck_class_role(db, user, class_id, required)` và `recheck_admin(db, user)`. Helper đọc lại `users.is_active`, `users.system_role` và `class_members.role` với `FOR SHARE`, **sau** khi đã lấy khóa hàng đích.
  - Mất vai trò lớp → 403.
  - Không còn là thành viên → 404.
  - Không còn là admin hoặc bị khóa tài khoản → 403.
- Áp dụng cho:
  - admin: tạo, sửa, xóa thành viên, lớp, người dùng (`admin/service.py`);
  - giảng viên: công bố, thu hồi, tải phiên bản mới, đổi visibility, duyệt/công bố/thu hồi câu luyện tập, lưu điểm nháp, công bố điểm.
- Test: ít nhất một test đồng thời cho admin (bị hạ quyền trong lúc chờ khóa hàng thành viên) và một cho giảng viên (bị xóa khỏi lớp trong lúc chờ khóa học liệu). Các đường còn lại có test đơn tuần tự: hạ quyền rồi gọi → 403/404.

## B4 — Lộ sự tồn tại của câu luyện tập chưa công bố (P0)

- `GET /practice/{id}/attempts/me` với sinh viên: câu không ở trạng thái `published` → 404, giống ID không tồn tại.
- Ngoại lệ: câu `retired` mà sinh viên **đã có** lượt làm → vẫn trả lịch sử làm bài của chính sinh viên đó.
- Rà mọi endpoint `/practice/{id}/...` của sinh viên theo cùng quy tắc.
- Test so sánh câu ẩn với ID không tồn tại (cùng mã lỗi, cùng body), thêm thành ca E-S mới.

## B5 — Bộ lọc gợi ý bỏ lọt hàm C có bộ định tính (P1)

- `hint_guard`: nhận diện khai báo hàm có `static`, `inline`, `extern`, `const`, `unsigned`, `signed`, `long`, `short`, `struct X`, con trỏ (`int *f(`, `char **g(`), cả trên một dòng lẫn nhiều dòng, cùng thân hàm hoàn chỉnh.
- Không xóa nhầm câu văn thường hoặc mã inline ngắn như `a[i]`, `p->next`. Các test hiện có của T17 phải vẫn đạt.
- Test: tối thiểu 8 ca dương (bị lọc) và 4 ca âm (giữ nguyên), cùng một test API kiểm câu trả lời đã lưu không còn thân hàm.

## B6 — Job ingest kẹt ở `processing` (P1)

- Mỗi vòng quét của worker (không chỉ lúc khởi động) chuyển version `processing` có claim quá 30 phút sang `failed`, kèm `error` rõ ràng. Giữ fencing: chỉ cập nhật nếu claim không đổi.
- `/reprocess` vẫn chỉ chạy từ `failed`.
- Test: giả lập API khởi động lại trong vòng 30 phút, rồi tiến thời gian qua 30 phút → version thành `failed` và reprocess được.

## Kiểm thử Codex chạy được

- Không có DB: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy app`, và các test không cần DB.
- Test DB và test đồng thời: Tech Lead chạy ngoài sandbox.

## Nghiệm thu (Tech Lead)

- `uv run pytest` toàn bộ trên PostgreSQL; chạy riêng các test đồng thời 5 lần liên tiếp (không flaky).
- `run_es.py`: mọi ca đạt, kể cả các ca mới.
- `alembic downgrade -1` rồi `upgrade head` đều chạy được.
- Codex review lại bản sửa ở chế độ read-only.
