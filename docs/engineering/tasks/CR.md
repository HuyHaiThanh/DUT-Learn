# CR — Hoàn thiện CRUD cơ bản (quản trị, giảng viên, tài khoản)

- Nhánh `feat/CR-basic-crud`, worktree `D:\Documents\DUT_LEARN\wt\CR`, tạo từ `main` (6ca6524).
- Mục tiêu: đóng các khoảng trống "tạo được nhưng không sửa/xóa được" trước khi bước vào T16–T18, để demo và hướng dẫn sử dụng không phải sửa DB bằng tay. **Không** thêm chức năng ngoài đề cương (F1–F10).
- Căn cứ: hợp đồng `docs/engineering/CONTRACT_V0.md` §3, §4, §5 (dòng CRUD tối thiểu), **§5.3 (mới, do Tech Lead viết trong commit brief này — đọc kỹ)**; bất biến I1–I7.
- Phản biện vòng 1 của Codex (read-only, 29/11) đã tích hợp: khóa đồng bộ với login, tuần tự hóa admin, khóa khi xóa học liệu, chặn hạ vai trò khi có lịch sử trợ giảng, `has_published_versions`, `Storage.delete`.
- Lý do và chi phí (KH v3 §7.3): việc phát sinh, ≈ 1 giờ người (review + duyệt UI). Không chạm đường găng truy xuất/LLM.

## Hiện trạng (đã kiểm 29/11)

| Thực thể | Đã có | Thiếu |
| --- | --- | --- |
| Người dùng (admin) | list, create | sửa tên/vai trò hệ thống, khóa/mở khóa, đặt lại mật khẩu |
| Tài khoản (mọi người) | login, logout, me | đổi mật khẩu của chính mình |
| Học phần (admin) | list, create | sửa, xóa khi chưa dùng |
| Lớp học phần (admin) | list, create | sửa mã/học kỳ/trạng thái mở–đóng, xóa khi trống |
| Thành viên (admin) | list, add, remove | đổi vai trò |
| Bài học (GV) | create, patch (tên, vị trí, công bố) | xóa khi chưa dùng |
| Học liệu (GV) | upload, version, patch, publish, revoke, reprocess | xóa học liệu **chưa từng công bố** |
| Bài tập (GV) | CRUD API đủ | nút xóa bài nháp trên giao diện |
| Câu luyện tập (GV) | create, patch, approve, publish, retire | xóa câu nháp |

## Phạm vi — máy chủ (`services/api`)

Mọi endpoint ghi theo quy ước hiện có: header CSRF, lỗi chuẩn `app/errors.py`, kiểm quyền bằng hàm trong `deps.py` (không viết lại trong router), ghi `audit_events` cho mọi thao tác admin (`action` = `update|delete|reset_password|change_role`, `detail` chỉ chứa **tên trường** đã đổi, không chứa mật khẩu/hash).

1. **`PATCH /api/admin/users/{id}`** — `{full_name?, system_role?, is_active?}` (email bất biến).
   - Admin không tự hạ vai trò hay tự khóa mình → 409 `self_lockout`.
   - Không được hạ/khóa admin đang hoạt động cuối cùng → 409 `last_admin`.
   - `is_active` chuyển `false` → thu hồi **mọi** phiên của người đó (`revoked_at = now()`) trong cùng transaction. Mở khóa lại không hồi sinh phiên cũ.
   - **Tuần tự hóa** mọi thay đổi `system_role/is_active` bằng `pg_advisory_xact_lock` (một khóa chung cho "tập admin"); sau khi có khóa, đọc lại actor (còn admin, còn hoạt động?), target và số admin hoạt động rồi mới quyết định. Actor mất quyền trong lúc chờ → 403.
2. **`POST /api/admin/users/{id}/password`** — `{password}` (cùng ràng buộc như tạo người dùng). Thu hồi mọi phiên của người đó. 204.
   - **Đồng bộ với đăng nhập:** reset mật khẩu, khóa tài khoản và đổi mật khẩu (mục 3) dùng **cùng khóa theo email** mà login trong `auth/service.py` đang dùng; lấy khóa trước khi đọc/xác minh hash, giữ đến commit; sau khi có khóa đọc lại `User` (bỏ bản trong identity map: `populate_existing`/`refresh`). Mục tiêu: login đã xác minh mật khẩu cũ không tạo được phiên sống sau khi reset/khóa commit; hai lần đổi mật khẩu đồng thời không cùng chấp nhận hash cũ.
3. **`POST /api/auth/password`** — `{current_password, new_password}` (user). Sai mật khẩu hiện tại → 400 `invalid_current_password`; tính vào **cùng bộ đếm** của đăng nhập (dùng lại cơ chế hiện có, không tạo bộ đếm riêng; lần sai phải ghi bền, không bị rollback): 5 lần sai đầu trả 400, request tiếp theo trong cửa sổ 15 phút trả 429 `too_many_attempts` (như `test_auth.py` cho login). Thành công: đổi hash, thu hồi các phiên **khác** của người đó, giữ phiên hiện tại. 204.
4. **`PATCH /api/admin/courses/{id}`** — `{code?, name?}`; trùng mã → 409 `conflict`. **`DELETE /api/admin/courses/{id}`** — chỉ khi không còn lớp nào → nếu còn: 409 `course_in_use`. 204.
5. **`PATCH /api/admin/classes/{id}`** — `{code?, term?, status?}` (`course_id` bất biến); trùng `(course_id, code, term)` → 409 `conflict`. Đổi `status` **tăng `content_version`** bằng SQL `content_version = content_version + 1` (cùng transaction) — invalidation bảo thủ cho cache T16; quyền vẫn kiểm trực tiếp ở `rag/scope.py`. Không bump khi đổi vai trò thành viên hay xóa học liệu chưa từng công bố. **`DELETE /api/admin/classes/{id}`** — chỉ khi lớp không còn thành viên, bài học, học liệu, bài tập, câu luyện tập, phiên trợ giảng, sự kiện học → nếu không: 409 `class_in_use` (gợi ý "đóng lớp" thay vì xóa). 204.
6. **`PATCH /api/admin/classes/{id}/members/{user_id}`** — `{role}`. 404 nếu không phải thành viên.
   - ~~Chặn `role_change_blocked`~~ — **thay ở vòng sửa 2** (review mã của Codex chỉ ra lách được bằng gỡ rồi ghi danh lại, và tranh chấp với phiên hỏi chưa commit): migration `0007_chat_message_asker_role` thêm `chat_messages.asker_role` (CHECK `lecturer|student`, NOT NULL sau backfill). `tutor/service.ask` ghi vai trò đã kiểm lúc hỏi. Khi người xem là sinh viên, tin assistant có `asker_role != 'student'` → `content=null`, `status=source_withdrawn`, không citation (hợp đồng §5.1). Backfill: lấy vai trò hiện tại trong `class_members` của người hỏi; không còn là thành viên → `lecturer` (bảo thủ). Đổi vai trò tự do, không còn 409.
   - `student → lecturer` được phép.
7. **`DELETE /api/lessons/{id}`** (lecturer của lớp) — chỉ khi không có học liệu, bài tập, câu luyện tập, phiên trợ giảng nào gắn với bài học → nếu có: 409 `lesson_in_use`. 204.
8. **`DELETE /api/materials/{id}`** (lecturer) — chỉ khi **không version nào từng công bố** (`published_at IS NULL` với mọi version) và không version nào đang `processing`; nếu không: 409 `material_in_use` (gợi ý "thu hồi").
   - **Khóa:** `SELECT … FOR UPDATE` material rồi mọi version theo thứ tự `version_no` (giống cách `materials/publication.py` và thêm version trong `materials/service.py` khóa material); đọc lại trạng thái/lịch sử công bố **sau** khi có khóa, giữ khóa đến commit. Worker claim trước → 409; DELETE trước → claim của worker không thấy job (không lỗi).
   - Kiểm đủ từng cạnh tham chiếu: `chat_sessions.material_id`, `citations.version_id` và `citations.chunk_id`, `practice_questions.source_version_id` và `source_chunk_id`, `reading_positions.material_id` và `version_id`, FK vòng `materials.active_version_id`. Có `chat_sessions`/`citations`/`practice_questions` → 409. Thứ tự xóa: reading_positions → `active_version_id = NULL` → versions (chunks cascade) → material. `learning_events.ref_id`, `idempotency_keys.response_ref_id`, `audit_events.target_id` là UUID đa hình không FK: không xóa.
   - Thêm `Storage.delete(key)` trong `materials/storage.py`, cùng kiểm tra chống thoát thư mục, chỉ nhận key lấy từ DB; gọi **sau commit**; file không còn hoặc lỗi xóa chỉ log (không ghi nội dung học liệu), vẫn 204. Không xóa file trước commit.
   - Không đổi `content_version` (học liệu chưa từng hiển thị). 204.
   - DTO học liệu cho **giảng viên** (`materials/schemas.py`) thêm `has_published_versions: bool` (từng có version `published_at IS NOT NULL`); giao diện dùng trường này, không suy luận từ `active_version_id` hay trạng thái bản mới nhất.
   - Sửa các đường hiện có có thể gặp material vừa bị xóa (`publication.py` kiểm tồn tại rồi `.one()`; `service.py` `.scalar_one()` khi thêm version; ingest worker) để lấy bản ghi có khóa và trả 404 / bỏ qua job thay vì 500 `NoResultFound`.
9. **`DELETE /api/practice/{id}`** (lecturer) — chỉ câu `draft` hoặc `approved` chưa có lượt làm và không bị câu nào `supersedes_id` trỏ tới → nếu không: 409 `invalid_transition`. 204.
10. Không có endpoint xóa người dùng (giữ lịch sử học tập; dùng khóa tài khoản).

Kiểm tồn tại trước khi xóa bằng truy vấn tường minh; thêm lớp chặn cuối `IntegrityError → 409 <code>_in_use` để không bao giờ trả 500 do FK.

### Test bắt buộc (`tests/test_admin_crud.py`, `tests/test_lessons.py`, `tests/test_materials.py`, `tests/test_practice.py`, `tests/test_auth.py`)

- Quyền: mỗi endpoint mới — chưa đăng nhập 401; user thường gọi admin 403; GV lớp khác / SV gọi xóa bài học, học liệu, câu luyện tập → 404 (không lộ tồn tại) hoặc 403 theo §4; thiếu CSRF bị chặn.
- `self_lockout`, `last_admin`; khóa tài khoản → cookie cũ của người đó nhận 401 ngay.
- Đặt lại mật khẩu → phiên cũ 401, đăng nhập bằng mật khẩu mới được.
- Đổi mật khẩu: sai hiện tại 400 + bị đếm; 5 lần sai → 429; đúng → phiên hiện tại vẫn dùng được, phiên khác 401.
- Xóa học phần/lớp/bài học/học liệu/câu luyện tập: trường hợp được xóa và từng trường hợp `*_in_use`; xóa học liệu từng công bố (kể cả đã revoke) → 409.
- Đóng lớp: SV nhận 404 ở `GET /classes/{id}`, `/tutor/ask`, `/tutor/sessions`, `/citations/{id}/open`, `/material-versions/{id}/file`, bài tập, luyện tập, tiến độ; `content_version` tăng; mở lại → khôi phục đúng quyền.
- Chuyển quyền với **cùng cookie**: hạ admin → `/admin/*` 403 ngay; `lecturer → student` (chưa có phiên trợ giảng) → mất quyền xem học liệu `visibility=lecturers` và bài nộp người khác; `role_change_blocked` khi đã có phiên trợ giảng.
- Đồng thời (hai connection/thread trên DB test thật): A hạ B và B hạ A cùng lúc → còn ≥ 1 admin; reset mật khẩu ↔ login bằng mật khẩu cũ không để lại phiên sống; khóa ↔ login; hai lần đổi mật khẩu đồng thời cùng mật khẩu cũ → chỉ một thành công; DELETE học liệu ↔ publish / ↔ thêm version / ↔ worker claim → không 500, kết quả nhất quán.
- Xóa học liệu: rollback không mất file; file đã mất vẫn 204; `has_published_versions` đúng với bản `revoked` từng công bố và bản `revoked` từ `ready`.
- Regression I5–I7 vẫn xanh. Admin không có membership vẫn không đọc được nội dung học thuật.
- Audit ghi đúng action, không chứa mật khẩu.

## Phạm vi — web (`apps/web`)

Theo design system hiện có (`docs/engineering/design-v1`, component `components/ui/*`, mẫu form/dialog trong `pages/admin/shared.tsx`). Văn bản tiếng Việt. Mọi thao tác xóa có hộp xác nhận nêu rõ hậu quả; lỗi 409 hiển thị `error.message` của máy chủ tại chỗ.

11. `pages/admin/Users.tsx`: sửa (tên, vai trò hệ thống), khóa/mở khóa (nhãn trạng thái "Đã khóa"), đặt lại mật khẩu. Không hiện nút tự khóa/tự hạ vai trò cho chính mình.
12. `pages/admin/Courses.tsx`, `pages/admin/Classes.tsx`: sửa, xóa; lớp có công tắc Mở/Đóng.
13. `pages/admin/Members.tsx`: đổi vai trò thành viên.
14. Menu người dùng (`App.tsx`): mục "Đổi mật khẩu" → dialog (mật khẩu hiện tại, mới, nhập lại; kiểm khớp phía client).
15. `pages/ClassPage.tsx`: xóa bài học. `features/materials.tsx`: nút xóa chỉ hiện với học liệu chưa từng công bố. `features/practice/Practice.tsx`: xóa câu nháp. Bài tập (`pages/class/Assignments.tsx` hoặc `features/assignments/*`): xóa bài nháp chưa có bài nộp.
16. `api/admin.ts`: thêm hàm gọi API mới. Sau mỗi thao tác thành công invalidate đúng query; thao tác có thể đổi quyền **của chính người đang dùng** (đổi vai trò thành viên, sửa chính mình) invalidate thêm `me`, lớp (`['class', id]`, danh sách lớp), materials, assignments, practice của lớp đó. Máy chủ vẫn là nơi quyết định quyền.
17. Test web (Vitest + Testing Library): mỗi màn hình **có chức năng tương ứng** có test sửa thành công, xóa qua hộp xác nhận, hiển thị lỗi 409 (`*_in_use`, `self_lockout`, `last_admin`, `role_change_blocked`); dialog đổi mật khẩu (không khớp, 400, 429, thành công); nút xóa học liệu ẩn khi `has_published_versions=true`.

## Không làm

- Không thêm thư viện, không đổi migration cũ. Không cần migration mới (nếu thấy cần, dừng và nêu trong báo cáo).
- Không sửa `CONTRACT_V0.md` (Tech Lead đã cập nhật §5.3).
- Không nhập hàng loạt CSV, không tìm kiếm/phân trang, không xóa người dùng.

## Nghiệm thu

- `uv run ruff check . ; uv run mypy app ; uv run pytest` (test cần DB do Tech Lead chạy ngoài sandbox; Codex chạy được phần không cần DB).
- `npm run lint ; npm run typecheck ; npm test ; npm run build`. Sandbox có thể chặn esbuild: ghi nguyên văn lỗi.
- Không push, không merge, không commit.

## Báo cáo cuối

Thay đổi / File chính / Kiểm thử đã chạy (lệnh + kết quả thật) / Chưa kiểm tra / Rủi ro / Đề xuất đổi hợp đồng.
