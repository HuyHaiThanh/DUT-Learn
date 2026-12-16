# RV3f — Web/ops fixes after the RV1/RV2 re-review (16/12/2026)

- Branch `feat/RV3f-web-ops`, worktree `D:\Documents\DUT_LEARN\wt\RV3f`, created from `main` (`fc40ca8`).
- Runs in parallel with RV3b (only `services/api`) and RV3o (Tech Lead: `apps/web/Dockerfile`, `apps/web/src/api/queryClient*`, `services/api/Dockerfile`). Do not touch those files.
- UI text stays Vietnamese; code and comments in English.

## File scope

- `apps/web/src/pages/Reader.tsx`, `apps/web/src/pages/Reader.test.tsx` (or the existing reader/tutor tests), `apps/web/src/features/tutor/TutorPanel.tsx` only if needed
- `deploy/hf-space/build_space.ps1`, `deploy/hf-space/test_build_space.ps1`

## W1 — Paging after opening a citation loses the original conversation (P2)

- Flow: ask in material A → open a citation in material B → next page, type a page number, or press ←/→. `navigate()` and the keydown handler in `Reader.tsx` call `setParams(search)` without state, so `location.state` (`source`, `tutorVersionId`, `tutorPageIndex`) is lost. The Reader then switches the tutor context to B and replaces `TutorPanel`, although the user never opened B from the list. "Quay lại" also loses `returnTo`.
- Fix: every in-reader page change keeps the current navigation state (pass `{ state: location.state, replace? }` consistently, or derive the tutor context from one place). Paging inside B must keep: the A conversation in the tutor panel, the "Quay lại" target, and the reader mode. Only `hl` is dropped when paging (as now).
- Tests (Vitest + Testing Library): open citation A→B, then (a) next-page button, (b) page number input, (c) ArrowRight key → tutor panel still shows A's session; "Quay lại" still returns to A. Plus the existing case "open from list, page, tutor follows the current material" stays green.

## W2 — Space build copies through junctions (P1, conditional)

- `Copy-Tree` uses `robocopy /E` and only checks reparse points at the **target**. A junction inside a source tree (for example `services/api/local-cache` → `data` or a private folder) is followed and its content copied, bypassing the material allowlist. The final guard only catches names like `.env*`, `private`, `evals`.
- Fix:
  - before copying, walk each source tree and **refuse** (exit 1, Vietnamese message naming the path) if any directory or file inside is a reparse point (junction or symlink); skip excluded directories (`node_modules`, etc.) in this walk only if they are also excluded from the copy;
  - also pass `/XJ` to robocopy as defence in depth.
- Tests in `test_build_space.ps1`: create a junction inside a temporary copy of a source tree (use a temp fixture, never the real repo) → build refuses and the target stays empty/unchanged; a file symlink case if the machine allows creating one (skip with a clear message if not permitted); existing 9 cases still pass.

## Acceptance (Tech Lead runs outside the sandbox)

- `npm run lint`, `npm run typecheck`, `npm test` (3 runs), `npm run build`.
- `powershell -File deploy/hf-space/test_build_space.ps1`; a real Space build into a scratch folder.
- E2E `scripts/e2e.ps1` 20/20.
- Report: changed files, new tests, what was not run in the sandbox.
