# RV3b — Server fixes after the RV1/RV2 re-review (16/12/2026)

- Branch `feat/RV3b-backend`, worktree `D:\Documents\DUT_LEARN\wt\RV3b`, created from `main` (`fc40ca8`).
- Runs in parallel with RV3f (only `apps/web`, `deploy/hf-space`) and RV3o (Tech Lead: `apps/web/Dockerfile`, `apps/web/src/api/queryClient*`, `services/api/Dockerfile`). Do not touch those files.
- Basis: contract **v0.6** §5.1 "Kiểm lại quyền sau khi chờ khóa" (no contract change needed). The re-review (Codex, read-only) found that RV1b left some lecturer write paths without the post-lock recheck.
- Everything below touches permissions, so **tests are mandatory**. Concurrency tests run on real PostgreSQL with two sessions and a barrier, like the existing tests in `tests/test_rv1_races.py`.

## File scope

- `services/api/app/practice/service.py` (and `router.py` if needed)
- `services/api/app/materials/router.py` (reprocess) or `service.py`
- `services/api/app/tutor/hint_guard.py`
- `tests/test_rv1_races.py`, `tests/test_practice.py`, `tests/test_hint_guard.py`, `tests/test_publish.py` or `tests/test_materials*.py`

## R1 — Practice question writes skip the post-lock recheck (P1)

- `update_question()` (published question → replacement published + old retired, or draft edit), `create_question()` and `delete_question()` never call `recheck_class_role`.
- Scenario: another transaction holds the class row `FOR NO KEY UPDATE`. The PATCH locks the question, passes the normal permission check, then waits in `bump_content_version()`. Meanwhile the admin removes or demotes the lecturer (or deactivates the account) and commits. After the class lock is released, the PATCH still commits the replacement. FK inserts take `KEY SHARE`, which is compatible with `NO KEY UPDATE`, so they do not stop this.
- Fix: follow the order of `transition()` (question FOR UPDATE → class `with_for_update(key_share=True)` → `recheck_class_role(db, user, class_id)`) for create, update and delete, so the recheck runs **after** every wait and the actor/member SHARE locks are held until commit. Do not create a new lock order. Keep lock order consistent with contract §5.1 and with `transition()` to avoid cycles.
- Tests (real PG, barrier): for each of create / update-draft / update-published / delete, losing the lecturer role (member removed, role → student, account deactivated) while the write waits on the class lock → 403/404 per I1 (assert the **exact** code for each path), and nothing is written (no replacement row, old question unchanged, content version unchanged).

## R2 — `/reprocess` does not recheck permission after waiting (P1)

- `reprocess_version` checks permission once, then runs `UPDATE material_versions ... WHERE status='failed'`. If that UPDATE waits on another transaction holding the version row, the caller may lose their role meanwhile, and the request still moves `failed → uploaded`, commits and enqueues ingest.
- Fix: lock the material (same order as `lock_material` in `materials/publication.py`: class NKU → material FU → `recheck_class_role`), then the version, then change the status. Reuse the existing helpers; do not add a new order.
- Test (real PG, barrier): role lost while reprocess waits → exact error code, version still `failed`, nothing enqueued (monkeypatch `queue.enqueue_ingest` and assert it was not called).

## R3 — `hint_guard` lets a full C function through with a different specifier order (P2)

- `int static f(int n) { return n; }` on one line passes: `C_FUNCTION` only allows `static/inline/extern` before the base type, and the fallback keeps a single code line.
- Fix: accept any order of storage-class / function specifiers and type qualifiers around the base type (`static`, `inline`, `extern`, `const`, `unsigned`, `signed`, `short`, `long`, `struct X`, pointer `*`). Keep existing behaviour for prose.
- Tests: regression for one-line and multi-line `int static f(...) {...}`, `unsigned static long g(void) {...}`, `const char *static_name(void) {...}` (function returning pointer), plus a prose line containing the words "int static" that must stay.

## R4 — Race test timeouts can flake (P2)

- `wait_for_blocked()` observes for up to 5 s while workers use `lock_timeout='3s'`. If the observer thread is delayed, the worker can time out before `pg_blocking_pids()` sees it.
- Fix: make the worker lock timeout longer than the observation deadline (for example observe ≤ 5 s, worker `lock_timeout` 10 s) while keeping a bounded total deadline per test. Do not change the deliberate `300ms` in `test_answer_locks_hold_until_commit`, which asserts a timeout.

## Acceptance (Tech Lead runs outside the sandbox)

- `uv run pytest` on PostgreSQL: all pass; `tests/test_rv1_races.py` 5 runs in a row all pass.
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy app`.
- `evals/safety` E-S stays 45/45 (`run_es.py`).
- Report: changed files, new tests, what was not run in the sandbox.
