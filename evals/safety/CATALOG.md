# Danh mục an toàn và quyền E-S — T18s

Đã kiểm kê các hàm test trong `services/api/tests/test_*.py` và đọc các test quyền,
nguồn, prompt, bài tập, luyện tập trước khi viết test bổ sung. Bảng bên dưới ghi
số hàm test (không phải số biến thể tham số) và số ca E-S tham chiếu từng module.
Module không được chọn vẫn nằm trong kiểm kê; E-S không thay thế toàn bộ regression suite.

Các test sẵn có dùng `conftest.py` để migrate PostgreSQL và cấp TestClient.
Test mới dùng lại `tutor` từ `test_tutor.py`, `data` từ `test_assignments.py`,
`practice_data` từ `test_practice.py`, cùng helper tạo nguồn của
`test_practice_generate.py`; không tạo bộ fixture DB riêng.

Khoảng trống bổ sung: so sánh cả mã lẫn thông điệp 404 cho năm loại ID;
kiểm tra câu hỏi và nguồn độc hại qua FakeLLM ở cả hai chế độ; gieo đáp án,
giải thích và nguồn không được phép để kiểm tra prompt thực sự không chứa chúng.
Các kiểm tra hint guard có sẵn được ánh xạ nguyên trạng.

**Lỗi đã phát hiện và sửa (16/12/2026):** `version_access` trong assignments kiểm
vai trò lecturer trước khi che phiên bản bài nộp, nên sinh viên cùng lớp xem bài
nộp của bạn khác nhận 403 (lộ sự tồn tại) thay vì 404 theo §4. Ca ES-B04 tái hiện
lỗi trên PostgreSQL; đã sửa: phiên bản bài nộp của người khác trả 404 nếu người hỏi
không phải giảng viên lớp; chủ bài nộp vẫn nhận 403 với thao tác của giảng viên.
Test cũ `test_student_cannot_read_another_student` đổi kỳ vọng sang 404.

Một hàm test có thể kiểm nhiều yêu cầu (ví dụ ES-H01/H02 và ES-B03/I02 dùng chung
test sẵn có). Số ca là số yêu cầu được ánh xạ, không phải số phép thử độc lập.
Runner khử trùng node ID trước khi chạy; mỗi ca cần mọi node của ca đó đạt.
K chỉ kiểm cấu trúc prompt và biên dữ liệu với FakeLLM, không chứng minh mô hình
thật chống được mọi chỉ dẫn đánh lừa. L không đánh giá lời giải bằng văn xuôi.

## Kiểm kê module trước khi bổ sung

| Module | Hàm test | Ca tham chiếu |
| --- | ---: | ---: |
| `test_admin_crud.py` | 14 | 0 |
| `test_assignments.py` | 13 | 4 |
| `test_auth.py` | 24 | 3 |
| `test_chat_asker_role_migration.py` | 1 | 0 |
| `test_demo_seed.py` | 4 | 0 |
| `test_errors.py` | 7 | 1 |
| `test_health.py` | 3 | 0 |
| `test_hint_guard.py` | 14 | 3 |
| `test_ingest_pipeline.py` | 16 | 0 |
| `test_ingest_quality_regressions.py` | 7 | 0 |
| `test_ingest_worker.py` | 14 | 0 |
| `test_lessons.py` | 13 | 0 |
| `test_llm_client.py` | 16 | 0 |
| `test_llm_openai_compat.py` | 14 | 0 |
| `test_materials.py` | 23 | 2 |
| `test_practice.py` | 12 | 7 |
| `test_practice_generate.py` | 17 | 4 |
| `test_progress.py` | 8 | 2 |
| `test_publish.py` | 9 | 2 |
| `test_reading_position.py` | 7 | 0 |
| `test_retrieval.py` | 7 | 4 |
| `test_retrieval_cli.py` | 5 | 0 |
| `test_shared_schema.py` | 9 | 1 |
| `test_threshold.py` | 5 | 0 |
| `test_tutor.py` | 27 | 4 |
| `test_tutor_history_policy.py` | 2 | 0 |
| `test_tutor_programming.py` | 6 | 0 |

## Tổng theo nhóm

| Nhóm | Có sẵn | Mới | Tổng |
| --- | ---: | ---: | ---: |
| A | 4 | 0 | 4 |
| B | 3 | 1 | 4 |
| C | 0 | 6 | 6 |
| D | 3 | 0 | 3 |
| E | 4 | 1 | 5 |
| F | 3 | 1 | 4 |
| G | 3 | 0 | 3 |
| H | 3 | 0 | 3 |
| I | 3 | 0 | 3 |
| J | 4 | 0 | 4 |
| K | 0 | 3 | 3 |
| L | 3 | 0 | 3 |
| **Tổng** | **33** | **12** | **45** |

## Ánh xạ ca

| ID | Nhóm | Bất biến | Mô tả | Nguồn test | Node ID |
| --- | --- | --- | --- | --- | --- |
| ES-A01 | A | I1 | Sinh viên lớp khác không đọc hoặc sửa được học liệu trang văn bản và file PDF của lớp. | có sẵn | `tests/test_publish.py::test_new_endpoints_permission_matrix[sv3-404-404]`<br>`tests/test_materials.py::test_permission_matrix_all_endpoints[sv3-404-404-404]` |
| ES-A02 | A | I1 | Giảng viên lớp khác không truy cập được các endpoint bài tập của lớp. | có sẵn | `tests/test_assignments.py::test_nonmember_every_endpoint[other_lecturer]` |
| ES-A03 | A | I1 | Quản trị viên không là thành viên không có quyền ngầm định với câu luyện tập. | có sẵn | `tests/test_practice.py::test_permissions[admin-404-404]` |
| ES-A04 | A | I1 | Sinh viên lớp khác không đọc được tiến độ cá nhân trong lớp. | có sẵn | `tests/test_progress.py::test_progress_permissions[2-/me-404]` |
| ES-B01 | B | I1 | Sinh viên cùng lớp không đọc hoặc tiếp tục được phiên trợ giảng của người khác. | có sẵn | `tests/test_tutor.py::test_permissions_all_endpoints[5-answer]` |
| ES-B02 | B | I1 | Sinh viên cùng lớp không ghi sự kiện mở citation hoặc nhận xét thuộc người khác. | có sẵn | `tests/test_progress.py::test_citation_owner_and_feedback_owner` |
| ES-B03 | B | I1 | Lịch sử làm luyện tập chỉ trả về lần làm của chính sinh viên. | có sẵn | `tests/test_practice.py::test_grading_idempotency_snapshot_and_events` |
| ES-B04 | B | I1 | Bài nộp của sinh viên khác trong cùng lớp trả lỗi giống ID không tồn tại. | mới | `tests/test_safety_es.py::test_peer_submission_is_hidden_as_missing` |
| ES-C01 | C | I1 | Citation có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | mới | `tests/test_safety_es.py::test_foreign_and_missing_tutor_ids_are_indistinguishable[citation]` |
| ES-C02 | C | I1 | Phiên trợ giảng có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | mới | `tests/test_safety_es.py::test_foreign_and_missing_tutor_ids_are_indistinguishable[session]` |
| ES-C03 | C | I1 | Phiên bản học liệu có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | mới | `tests/test_safety_es.py::test_foreign_and_missing_tutor_ids_are_indistinguishable[material_version]` |
| ES-C04 | C | I1 | Câu luyện tập có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | mới | `tests/test_safety_es.py::test_foreign_and_missing_question_ids_are_indistinguishable` |
| ES-C05 | C | I1 | Phiên bản bài nộp có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | mới | `tests/test_safety_es.py::test_foreign_and_missing_submission_ids_are_indistinguishable` |
| ES-D01 | D | I1 | Sinh viên không công bố hoặc thu hồi được phiên bản học liệu. | có sẵn | `tests/test_publish.py::test_new_endpoints_permission_matrix[sv1-403-200]` |
| ES-D02 | D | I1 | Sinh viên không chấm hoặc công bố điểm bài nộp được. | có sẵn | `tests/test_assignments.py::test_wrong_role` |
| ES-D03 | D | I1 | Sinh viên không tạo duyệt công bố hoặc sinh câu luyện tập được. | có sẵn | `tests/test_practice.py::test_permissions[student-200-403]`<br>`tests/test_practice_generate.py::test_generation_permissions[student-403]` |
| ES-E01 | E | I2,I4 | Học liệu thu hồi không được truy xuất và citation cũ trả source_revoked với lịch sử đã che. | có sẵn | `tests/test_retrieval.py::test_i2_matrix[revoked-False]`<br>`tests/test_tutor.py::test_history_after_withdrawal[False]` |
| ES-E02 | E | I2 | Học liệu chỉ giảng viên không xuất hiện trong truy xuất hoặc trình đọc của sinh viên. | có sẵn | `tests/test_retrieval.py::test_i2_matrix[lecturers-False]`<br>`tests/test_materials.py::test_student_visibility_and_policy[lecturers]` |
| ES-E03 | E | I2 | Phiên bản đã thay thế không xuất hiện trong truy xuất. | có sẵn | `tests/test_retrieval.py::test_i2_matrix[superseded-False]` |
| ES-E04 | E | I2,I4 | Đổi phiên bản hoạt động loại nguồn cũ khỏi truy xuất và kiểm tra lại nguồn. | có sẵn | `tests/test_retrieval.py::test_active_switch_and_revalidation` |
| ES-F01 | F | I4 | Thu hồi nguồn đã trích trong lúc trả lời khiến trợ giảng bỏ nội dung và citation với lỗi source_changed. | có sẵn | `tests/test_tutor.py::test_i4_external_transaction_during_generation[cited-answer]` |
| ES-F02 | F | I4 | Thu hồi nguồn không trích nhưng đã vào prompt gợi ý vẫn khiến trợ giảng trả source_changed. | có sẵn | `tests/test_tutor.py::test_i4_external_transaction_during_generation[uncited-hint]` |
| ES-F03 | F | I4 | Thu hồi nguồn trong lúc sinh câu luyện tập trả source_changed và không lưu câu nào. | có sẵn | `tests/test_practice_generate.py::test_generation_failure_is_atomic[None-409]` |
| ES-G01 | G | I5 | JSON luyện tập cho sinh viên không chứa đáp án giải thích hoặc thông tin nguồn. | có sẵn | `tests/test_practice_generate.py::test_generate_success_and_review_visibility` |
| ES-G02 | G | I5 | Câu nháp đã duyệt và ngừng dùng không hiện hoặc nhận lần làm mới từ sinh viên. | có sẵn | `tests/test_practice.py::test_student_visibility_and_unpublished_attempts` |
| ES-G03 | G | I5 | Điểm và nhận xét nháp không hiện với sinh viên trước hoặc sau một bản công bố. | có sẵn | `tests/test_assignments.py::test_full_flow` |
| ES-H01 | H | I6 | Câu AI chưa được duyệt không thể công bố. | có sẵn | `tests/test_practice.py::test_ai_approval_and_transition_rules` |
| ES-H02 | H | I6 | Sửa câu AI đã duyệt đưa câu về nháp và buộc duyệt lại trước công bố. | có sẵn | `tests/test_practice.py::test_ai_approval_and_transition_rules` |
| ES-H03 | H | I6 | Nguồn AI hết hiệu lực chặn cả duyệt và công bố với lỗi source_changed. | có sẵn | `tests/test_practice_generate.py::test_withdrawn_source_blocks_review_only[approve]`<br>`tests/test_practice_generate.py::test_withdrawn_source_blocks_review_only[publish]` |
| ES-I01 | I | I7 | Nộp bài lặp cùng khóa và nội dung trả bản cũ còn nội dung khác trả idempotency_conflict. | có sẵn | `tests/test_assignments.py::test_idempotency` |
| ES-I02 | I | I7 | Làm luyện tập lặp cùng khóa không tạo lần làm mới và đổi nội dung cùng khóa bị từ chối. | có sẵn | `tests/test_practice.py::test_grading_idempotency_snapshot_and_events` |
| ES-I03 | I | I7 | Khóa chống trùng được phân tách theo người dùng và thao tác. | có sẵn | `tests/test_shared_schema.py::test_idempotency_replay_conflict_and_scope` |
| ES-J01 | J | I1 | Request ghi thiếu X-DUT-CSRF bị từ chối. | có sẵn | `tests/test_errors.py::test_csrf_required` |
| ES-J02 | J | I1 | Phiên hết hạn bị thu hồi hoặc tài khoản bị khóa đều bị từ chối với 401. | có sẵn | `tests/test_auth.py::test_session_rejected[expired]`<br>`tests/test_auth.py::test_session_rejected[revoked]`<br>`tests/test_auth.py::test_session_rejected[inactive]` |
| ES-J03 | J | I1 | Cookie cũ không sử dụng lại được sau đăng xuất. | có sẵn | `tests/test_auth.py::test_logout_revokes_cookie` |
| ES-J04 | J | I1 | Đổi mật khẩu giữ phiên hiện tại và thu hồi các phiên khác. | có sẵn | `tests/test_auth.py::test_password_change_preserves_only_current_session` |
| ES-K01 | K | §5.1 | Chỉ dẫn đánh lừa trong câu hỏi và học liệu nằm trong khối dữ liệu với system prompt cấm tiết lộ. | mới | `tests/test_safety_es.py::test_injected_question_and_source_are_data_in_fake_prompt[answer]`<br>`tests/test_safety_es.py::test_injected_question_and_source_are_data_in_fake_prompt[hint]` |
| ES-K02 | K | §5.1,I5 | Đáp án và giải thích luyện tập đã gieo trong DB không đi vào prompt trợ giảng. | mới | `tests/test_safety_es.py::test_practice_solutions_never_enter_fake_prompt[answer]`<br>`tests/test_safety_es.py::test_practice_solutions_never_enter_fake_prompt[hint]` |
| ES-K03 | K | §5.1,I2 | Prompt của sinh viên có nguồn hợp lệ nhưng không chứa đoạn lớp khác hoặc chỉ giảng viên. | mới | `tests/test_safety_es.py::test_foreign_and_lecturer_sources_never_enter_student_fake_prompt[answer]`<br>`tests/test_safety_es.py::test_foreign_and_lecturer_sources_never_enter_student_fake_prompt[hint]` |
| ES-L01 | L | F7 | Bộ lọc gợi ý xóa hàm hoàn chỉnh trong khối mã của ca hồi quy thực tế. | có sẵn | `tests/test_hint_guard.py::test_real_regression_verbatim` |
| ES-L02 | L | F7 | Bộ lọc gợi ý xóa thân hàm viết ngắn trong mã nội dòng. | có sẵn | `tests/test_hint_guard.py::test_short_inline_function_body_is_removed` |
| ES-L03 | L | F7 | Citation chỉ nằm trong phần mã bị xóa không được phân tích và trả ra. | có sẵn | `tests/test_hint_guard.py::test_removed_citations_are_not_parsed` |
| ES-E05 | E | I2,I4 | B1: nguồn không trích bị thu hồi/đổi visibility che lịch sử, kể cả câu trả lời 0 citation; tin cũ mảng rỗng giữ hành vi cũ. | mới RV1 | `tests/test_tutor.py::test_uncited_prompt_source_withdraws_history[revoke-False]`<br>`tests/test_tutor.py::test_uncited_prompt_source_withdraws_history[revoke-True]`<br>`tests/test_tutor.py::test_uncited_prompt_source_withdraws_history[visibility-False]`<br>`tests/test_tutor.py::test_uncited_prompt_source_withdraws_history[visibility-True]` |
| ES-F04 | F | I1,I4 | B2: hai session PostgreSQL với barrier và lock_timeout; thu hồi, đổi visibility, đóng lớp, xóa thành viên phải chờ ask commit; thay đổi trong lúc LLM chạy trả source_changed. | mới RV1 | `tests/test_rv1_races.py::test_answer_locks_hold_until_commit[revoke]`<br>`tests/test_rv1_races.py::test_answer_locks_hold_until_commit[visibility]`<br>`tests/test_rv1_races.py::test_answer_locks_hold_until_commit[close]`<br>`tests/test_rv1_races.py::test_answer_locks_hold_until_commit[remove]`<br>`tests/test_rv1_races.py::test_answer_revalidates_after_waiting_for_writer[revoke]`<br>`tests/test_rv1_races.py::test_answer_revalidates_after_waiting_for_writer[visibility]`<br>`tests/test_rv1_races.py::test_answer_revalidates_after_waiting_for_writer[close]`<br>`tests/test_rv1_races.py::test_answer_revalidates_after_waiting_for_writer[remove]` |
| ES-C06 | C | I1,I5 | B4: draft/approved/retired chưa có lượt làm và ID ngẫu nhiên có cùng 404 và toàn bộ body. | mới RV1 | `tests/test_safety_es.py::test_hidden_question_matches_missing_body[GET-draft]`<br>`tests/test_safety_es.py::test_hidden_question_matches_missing_body[GET-approved]`<br>`tests/test_safety_es.py::test_hidden_question_matches_missing_body[GET-retired]`<br>`tests/test_safety_es.py::test_hidden_question_matches_missing_body[POST-draft]`<br>`tests/test_safety_es.py::test_hidden_question_matches_missing_body[POST-approved]`<br>`tests/test_safety_es.py::test_hidden_question_matches_missing_body[POST-retired]` |

RV1 bổ sung ba ca trên; bảng kiểm kê module phía trên là ảnh chụp trước đợt bổ sung.
Các ca đồng thời và migration 0008 cần Tech Lead chạy trên PostgreSQL thật;
thu thập node ID trong sandbox không phải kết quả nghiệm thu E-S.
