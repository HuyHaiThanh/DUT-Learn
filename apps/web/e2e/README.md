# T26 — Bàn giao kiểm thử

Chạy thật: từ gốc repo `./scripts/e2e.ps1`. Cấu hình, tài khoản seed,
cách ly DB, hiệu chỉnh E5 và giới hạn nằm trong
[`RUN_DEV.md`](../../../docs/engineering/RUN_DEV.md#kiểm-thử-đầu-cuối-t26).
Không cần tải trình duyệt; dùng Edge sẵn có. Không sửa `src/` hoặc API, không commit.

## Kết quả trong sandbox ngày 16/12/2026

| Lệnh | Kết quả thật |
| --- | --- |
| `npm install -D @playwright/test` | Thất bại: npm-cache mặc định bị EPERM; cache trong worktree vẫn gặp `spawn EPERM` ở install scripts |
| `npm install -D @playwright/test --ignore-scripts` với cache trong worktree | Đạt; không tải browser |
| `npm install -D @types/node --ignore-scripts` với cache trong worktree | Đạt; cần cho `process.env` và API Node trong cấu hình/E2E |
| `npm run lint` | Đạt |
| `npm run typecheck` | Đạt, bao gồm `e2e/**/*.ts` và Playwright config |
| `npm test` | Không khởi động được: `failed to load config ... vite.config.ts`, `Error: spawn EPERM` tại esbuild `ensureServiceIsRunning` |
| `python -m py_compile e2e/fake_llm.py e2e/calibrate.py e2e/reset_db.py e2e/smoke_fake_llm.py` | Đạt |
| `python e2e/smoke_fake_llm.py` | `fake_llm: answer, hint, practice JSON, real citation parser OK` |
| `npx playwright test --list` | `Total: 18 tests in 9 files`, desktop và mobile |
| PowerShell AST parse `scripts/e2e.ps1` | Đạt; script UTF-8 BOM để Windows PowerShell 5.1 đọc đúng dấu |
| Gọi script với `DUT_DATABASE_URL` dev 5433 | Từ chối trước Docker/SQL như thiết kế |
| `git diff --check` | Đạt |
| `uv run ruff check .`, `uv run mypy app`, `uv run pytest` trong `services/api` | Cả ba bị chặn trước khi chạy: lỗi uv cache bên dưới |

Lỗi backend nguyên văn:

```text
error: Failed to initialize cache at `C:\Users\Admin\AppData\Local\uv\cache`
  Caused by: failed to open file `C:\Users\Admin\AppData\Local\uv\cache\sdists-v9\.git`: Access is denied. (os error 5)
```

Yêu cầu chạy lại npm install, Vitest và các kiểm tra backend ngoài sandbox đều
bị hệ thống phê duyệt từ chối: `Rejected("approval request failed")`;
không có lý do chi tiết hơn. Không thay kết quả bằng mock hoặc bỏ test.
Sau khi tắt install scripts, npm báo 12 vulnerabilities (9 moderate, 2 high,
1 critical); không chạy `audit fix` vì ngoài phạm vi task.

## Kết quả nghiệm thu (16/12/2026)

- Tech Lead chạy `./scripts/e2e.ps1` ngoài sandbox: 18/18 hai lượt liên tiếp.
- Cosine E5: câu đúng 0,9175; câu ngoài học liệu 0,7823; ngưỡng E2E 0,8499.
- `04-revoke.e2e.ts`: hỏi lại trong ngữ cảnh học liệu đã thu hồi trả 404 theo I1;
  giao diện nay báo rõ lý do (đã sửa `TutorPanel`), test kiểm hành vi này thay cho
  `test.fail()`.
- Câu GV soạn không có bước Duyệt theo CONTRACT §5.2 và code hiện có; test công bố
  trực tiếp. Câu AI nháp có nguồn, nút Duyệt và chưa hiện với SV. Không đề xuất
  đổi hợp đồng cho hành vi này.
- LLM giả chỉ chứng minh luồng tích hợp tất định, không chứng minh chất lượng
  trả lời của mô hình thật. Cần chạy lại ngoài sandbox bằng script bàn giao.
