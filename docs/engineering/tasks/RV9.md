# RV9 — Sửa tài liệu sau rà soát đối chiếu tài liệu – mã

Nguồn: Codex rà soát chỉ đọc ngày 17/12/2026 (README, hợp đồng, RUN_DEV, DEMO_LOCAL, DEPLOY_DEMO, README thực nghiệm, script). Tech Lead kiểm lại từng mục trên mã; chỉ sửa tài liệu, không đổi hành vi.

| Mục | Mức | Sửa |
| --- | --- | --- |
| Hợp đồng nói bộ lọc gợi ý "bảo đảm không có mã"; thực tế dòng lệnh đơn (`x = 1;`, `x++;`) còn lại | P2 | Ghi đúng phạm vi bộ lọc |
| EX01 nói API tự làm nóng model lúc khởi động; chưa có | P2 | Ghi: làm nóng bằng `demo-warmup.ps1`/CLI `--warm` |
| `demo-warmup.ps1` hướng dẫn đặt `OLLAMA_KEEP_ALIVE`; API luôn gửi `keep_alive` từ `DUT_LLM_KEEP_ALIVE` | P2 | Script và DEMO_LOCAL hướng dẫn `DUT_LLM_KEEP_ALIVE=3h` |
| RUN_DEV mô tả `thresholds.json` là cấu hình truy xuất | P2 | Mô tả điều kiện ghi và nội dung thật |
| Cây thư mục đặt backup/restore ở `infra/` | P3 | `scripts/` |
| `content_version` "tăng với mọi revoke" | P3 | Chỉ khi revoke làm mất bản đang hiệu lực |
| TTFT warm EX01 `0,1–0,15 s` | P3 | `0,11–0,17 s` theo dữ liệu thô |
| Thứ tự đọc PDF nhiều cột "theo PyMuPDF" | P3 | Ứng dụng tự sắp cột từ tọa độ |
| Thông báo 503 trích sai | P3 | “Không kết nối được mô hình ngôn ngữ.” |
