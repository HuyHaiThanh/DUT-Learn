# RV4b — Server fixes from the full audit of main (16/12/2026)

- Branch `feat/RV4b-backend`, worktree `D:\Documents\DUT_LEARN\wt\RV4b`, created from `main` (`8b456e1`).
- Only `services/api` (app + tests). The Tech Lead works in parallel on `README.md`, `docs/`, `deploy/`, `scripts/`, `apps/web` — do not touch those.
- Source: a read-only, adversarially verified audit of `main` (domain and lifecycle sweeps). Every item below was traced end to end. Contract **v0.6** §5.1 "Kiểm lại quyền sau khi chờ khóa" already covers B1 and B2 (publication is listed as a privileged write); no contract change except the note in B4.
- Items touching permissions need real-PostgreSQL tests with two sessions and a barrier, like `tests/test_rv1_races.py`. Each new race test must fail on the current code.

## B1 — Assignment writes skip the post-lock recheck (P1)

- `assignments/service.py` `create_assignment`, `update_assignment` (including status transitions publish / close / reopen and `lesson_id` changes) and `delete_assignment` check the role only through plain reads (`access()`), then write. A demotion, removal or deactivation that commits while the write waits (on the assignment row lock, or on an FK `KEY SHARE` against `users` / `lessons`) does not stop the write.
- Fix: same pattern as `save_grade` and RV3b practice: lock the target (the assignment row for update/delete; for create, the class with `with_for_update(key_share=True)`, and the lesson row `FOR KEY SHARE` if `lesson_id` is given), then `recheck_class_role(db, user, class_id)` before writing. Keep the lock order of contract §5.1 (target → class NKU → recheck), so no cycle with publication or admin paths.
- Tests: create, publish, close, reopen, patch lesson_id, delete × (member removed, role → student, account deactivated) while the write waits → exact 403/404 (I1), nothing written (no row, no status change, no audit row).

## B2 — Lesson writes skip the post-lock recheck (P1)

- `courses/service.py` `create_lesson` locks the class `FOR UPDATE` but never rechecks; `update_lesson` (including `is_published`) and `delete_lesson` take no lock at all. Authorization is only the dependency (`require_class_lecturer`, `lesson_for_lecturer`), which uses plain reads.
- Fix: create → keep the class lock, then `recheck_class_role`. Update and delete → lock the lesson row `FOR UPDATE`, then the class `with_for_update(key_share=True)`, then `recheck_class_role`, then write. Check that this order does not conflict with the practice and material paths that lock the class (they lock their own row, then the class).
- Tests: create, update (title, `is_published` true/false, order), delete × the three losses → exact code, no lesson change, no audit row.

## B3 — `POST /events` deadlocks with an admin class PATCH/DELETE (P2)

- `progress/service.py:88` locks `users(actor)` `FOR NO KEY UPDATE` for dedupe, and the commit then inserts `learning_events` (FK `KEY SHARE` on `classes`). An admin who is also a member of that class PATCHes or DELETEs it: `classes FOR UPDATE` → `recheck_admin` → `users FOR SHARE`. That is a cycle, and PostgreSQL aborts one side with a 500.
- Fix: take the class row `FOR KEY SHARE` **before** locking the user row (so the event waits behind the admin's `FOR UPDATE` without holding anything the admin needs), or replace the user-row lock with `pg_advisory_xact_lock` keyed on (user, type, ref). Choose the smaller change; explain the choice in the report.
- Test (real PG): an admin-member closes the class while the same user posts an event, using a barrier → both finish without deadlock (the event either lands before the close or returns the contract's code for a closed class); run it 5 times.

## B4 — A long question crashes `ask` with 500 under the real E5 embedder (P2)

- `rag/embedder.py:92` raises `ValueError` when `query: ` + question is longer than 512 XLM-R tokens. A question of 2000 characters or fewer that contains code easily exceeds that, and nothing catches the error.
- Fix: for **queries only**, truncate to the model limit (512 tokens including the prefix and special tokens) instead of raising. Keep the strict check for passages (ingest guarantees chunk size). BM25 and the prompt still use the full question.
- Add one line to `docs/engineering/CONTRACT_V0.md` §5.1 or §2 (where the e5 limit is stated): "câu hỏi dài hơn 512 token chỉ bị cắt khi tạo embedding truy vấn; BM25 và prompt dùng nguyên câu". That is the only contract edit allowed.
- Test: unit test with a tokenizer that has a real 512 limit (a small fake with `max_seq_length` semantics is fine, or the real tokenizer marked to skip when the model is absent) → `embed_query` returns a vector for a 2000-character, token-heavy question; passages still raise.

## B5 — Page text returns 500 for a version that cannot be extracted (P2)

- `materials/router.py:252` (`page_text`) only catches `FileNotFoundError`. For a `failed` version (encrypted or corrupt PDF), `canonical_document` raises `ValueError` / `pymupdf.FileDataError` again → 500, and the extraction repeats on every request.
- Fix: return 409 `invalid_state` with a Vietnamese message ("Học liệu này xử lý lỗi, không đọc được.") for versions whose status is `failed`, before extracting; also catch extraction errors from `canonical_document` and map them to the same 409. Do not change the `file` endpoint.
- Test: upload a `%PDF-` file that is not a valid PDF, let ingest fail, then GET page text → 409, not 500.

## B6 — NUL characters give 500 instead of 422 (P2/P3)

- psycopg 3 refuses `\x00` in text parameters and raises `DataError`. No handler maps it, so login (no auth needed), idempotency keys, material titles/notes, submissions and practice responses all return 500 with a stack trace in the log.
- Fix: register an exception handler for `sqlalchemy.exc.DataError` that returns 422 `validation_error` ("Dữ liệu không hợp lệ.") through the existing `error_response`, after rollback. Also reject NUL in `LoginInput` (email, password) at schema level, so login never reaches the DB with it.
- Tests: login with `"a\u0000@x.vn"` → 422; material title with NUL → 422; idempotency key with NUL → 422.

## Out of scope (decided)

- Student writes (submit, practice attempt, events) racing a member removal are not privileged writes under §5.1; leave them.

## Acceptance (Tech Lead runs outside the sandbox)

- `uv run pytest` on PostgreSQL all pass; `tests/test_rv1_races.py` and any new race file 5 runs in a row pass; new race tests fail on the old code.
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy app`; E-S `run_es.py` 45/45.
- Report: changed files, how each item was fixed (B3: which option and why), tests added, what could not run in the sandbox.
