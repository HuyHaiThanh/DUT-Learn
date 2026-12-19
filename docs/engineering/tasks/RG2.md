# RG2 — Xếp hạng lại bằng cross-encoder và cổng thiếu căn cứ theo điểm xếp hạng lại

- Nhánh `feat/RG2-rerank`, worktree `D:\Documents\DUT_LEARN\wt\RG2`, tạo từ `main` (chạy song song RG1; nếu RG1 merge trước thì rebase, vì cả hai sửa `retriever.py`).
- Căn cứ: hợp đồng §4 (I2), §5.1 (cổng thiếu căn cứ, ngân sách ngữ cảnh và kiểm lại cổng sau khi cắt — RV8, vết truy xuất, quy tắc chọn ngưỡng).
- Mục đích: cấu hình thực nghiệm bổ sung cho T24 (ablation). Cắt đầu tiên nếu chưa nghiệm thu xong tối 23/12.
- **Không migration.** Không thêm dependency Python: `sentence_transformers.CrossEncoder` có sẵn trong bản đã khóa (5.7.0). Tải thêm trọng số mô hình vào `HF_HOME` (ổ D:), **không commit trọng số**.

## Vấn đề

1. **Thứ hạng:** trang đúng có khi nằm ở hạng 6–10 (R25 hạng 10), nhưng prompt chỉ lấy 5 đoạn đầu. Embedding hai tháp (bi-encoder) và BM25 chấm câu hỏi và đoạn riêng rẽ; cross-encoder đọc cặp (câu hỏi, đoạn) cùng lúc nên chính xác hơn, đổi lại tốn thời gian hơn.
2. **Cổng thiếu căn cứ:** cosine của e5 dồn trong 0,84–0,93 (dev: AUROC 0,858; câu không trả lời được khó nhất 0,908). Ngưỡng hiện là 0, tức cổng đang tắt. Điểm cross-encoder qua sigmoid trải trên 0–1 và thường tách câu trả lời được/không được rõ hơn — cần đo, không giả định.

## Thiết kế

### Mô hình

- Mặc định `BAAI/bge-reranker-v2-m3` (đa ngôn ngữ, có tiếng Việt). Đọc model card khi tải: ghi giấy phép và số tham số vào báo cáo. Nếu giấy phép không cho dùng trong đồ án hoặc mô hình không chạy được, dùng phương án thay thế và báo lại, không tự chọn mô hình thứ ba.
- Nạp: `CrossEncoder(name, max_length=DUT_RERANK_MAX_LENGTH, activation_fn=torch.nn.Sigmoid(), device="cuda" nếu có, ngược lại "cpu")` — từ sentence-transformers 5.4 các tham số này là keyword-only. Một instance mỗi tên mô hình mỗi tiến trình, khóa `RLock` như `E5Embedder`.
- Cấu hình (`Settings`):
  - `DUT_RERANKER: Literal["none", "bge"] = "none"`
  - `DUT_RERANK_MODEL = "BAAI/bge-reranker-v2-m3"`
  - `DUT_RERANK_CANDIDATES: int = 20` (> 0)
  - `DUT_RERANK_MAX_LENGTH: int = 1024` (câu hỏi + đoạn ≤ 512 token e5; tokenizer của reranker khác e5 nên chừa biên)
  - `DUT_RERANK_BATCH: int = 8`
  - `DUT_MIN_SCORE_RERANK: float = 0.0`

### `app/rag/rerank.py` (mới)

- `Reranker` Protocol: `score(query: str, passages: list[str]) -> list[float]`.
- `CrossEncoderReranker` (thật), `FakeReranker` (test: điểm tất định theo số token chung, thang 0–1).
- `RerankerUnavailable(Exception)`: lỗi nạp/chạy mô hình. Không ghi nội dung câu hỏi/đoạn vào log.

### `RerankingRetriever` (bọc một `Retriever`, cùng chữ ký)

1. Gọi retriever gốc (dense hoặc hybrid, có hoặc không `+ctx` của RG1) với `k = max(DUT_RERANK_CANDIDATES, k)` và cùng `asker_role`, preference. Kết quả gốc **đã qua bước kiểm lại I2** của retriever gốc → bước xếp hạng lại **chỉ sắp lại các đoạn đã hợp lệ, không bao giờ lấy thêm đoạn**.
2. Chuỗi chấm cho mỗi đoạn: văn bản đoạn; nếu RG1 có trong nhánh và cờ `chunk_context` bật thì dùng `{section_path}\n{text}`. Câu hỏi giữ nguyên (không thêm `query: `).
3. `rerank_score` = điểm sigmoid. Thứ tự = giảm dần `rerank_score + bonus`, trong đó `bonus` = `prefer_material_bonus`/`prefer_page_bonus` như dense khi preference hợp lệ (chỉ đổi thứ tự, **không** đổi điểm dùng cho cổng). Hòa → hạng gốc.
4. Trả `k` đoạn đầu. `Hit` thêm `rerank_score: float | None` và `retrieval_rank: int | None` (hạng trước khi xếp lại, để phân tích lỗi). `rank` = thứ tự cuối.
5. `RetrievalResult` thêm:
   - `reranker: str | None` (tên mô hình hoặc `None`);
   - `gate_kind: Literal["cosine", "rerank"]`;
   - `top_score: float | None` = max `rerank_score` của các hit cuối khi `gate_kind="rerank"`, ngược lại = `top_cosine`. `top_cosine` giữ nguyên như cũ (vẫn ghi trong trace).
   - `timings_ms["rerank"]`.
6. `get_retriever(settings)`: `reranker == "bge"` → bọc retriever gốc.

### Cổng thiếu căn cứ (sửa `app/rag/threshold.py`, `app/tutor/service.py`)

- `passes_evidence_gate(result, threshold)` dùng `result.top_score`.
- Ngưỡng: `gate_kind="rerank"` → `DUT_MIN_SCORE_RERANK`; ngược lại như cũ (`MIN_SCORE_DENSE`/`MIN_SCORE_HYBRID`).
- Bước kiểm lại cổng sau khi cắt ngân sách (RV8, `service.py` dòng `used_scores`) phải dùng **cùng loại điểm** với `gate_kind`. Thêm hàm `gate_score(hit, kind)` dùng chung để không lệch.
- Nhãn `chat_messages.retriever`: thêm hậu tố `+rerank` (ví dụ `hybrid+rerank`, `hybrid+ctx+rerank`).
- `insufficient_evidence` khi điểm thấp: giữ nguyên văn bản và hành vi (không gọi LLM).
- Lỗi reranker → `APIError(503, "reranker_unavailable", "Mô hình xếp hạng chưa sẵn sàng. Vui lòng thử lại sau.")`, xử lý giống `embedding_unavailable` (không lưu tin nhắn). Web: cùng nhánh hiển thị với lỗi 503 hiện có; kiểm mã lỗi lạ có được hiển thị chung không, nếu không thì thêm một dòng ánh xạ.

### CLI đánh giá và ngưỡng

- `python -m app.rag.retriever ... --reranker none|bge` (mặc định theo `Settings`).
- `run_questions` quét ngưỡng trên `top_score` (không còn hard-code `top_cosine`); `thresholds.json` ghi `gate_kind`. Thêm cờ `--gate-score cosine|rerank` để in **cả hai** bảng quét và AUROC cho cùng lượt chạy (phục vụ so sánh trong Chương 4).
- `run.json` ghi `reranker`, `rerank_candidates`, `rerank_max_length`, thiết bị (`cuda`/`cpu`).

### Làm nóng demo

`scripts/demo-warmup.ps1` không cần đổi nếu câu hỏi làm nóng đi qua `/tutor/ask` (mô hình được nạp ở lượt đầu); kiểm lại và ghi vào `RUN_DEV.md` thời gian nạp lần đầu.

## Ngân sách độ trễ (điều kiện nghiệm thu)

Đo trên bộ dev (36 + 9 câu), 20 ứng viên, sau khi đã nạp mô hình:

| Chế độ | Ngưỡng `rerank` p95 |
| --- | --- |
| API chạy native, GPU (cùng Qwen, VRAM tổng ≤ 11 GB) | ≤ 0,5 s |
| Compose `full` (torch CPU, RV2) | ≤ 1,5 s |

Vượt ở CPU → thử `DUT_RERANK_CANDIDATES=10`, ghi cả hai số. Vẫn vượt → báo cáo ghi "chỉ bật trên GPU", demo dùng chế độ native. Ghi VRAM lớn nhất quan sát khi Qwen và reranker cùng nạp.

## Phạm vi file

- `app/rag/rerank.py` (mới), `app/rag/retriever.py`, `app/rag/threshold.py`, `app/config.py`, `app/tutor/service.py`, `app/tutor/budget.py` (nếu cần cho `gate_score`), `app/errors.py`/handler nếu cần mã lỗi mới.
- Test: `tests/test_rerank.py` (mới); cập nhật test cổng ngưỡng hiện có.
- `docs/engineering/RUN_DEV.md`: tải mô hình (`HF_HOME`), cờ, số đo độ trễ.
- `docs/engineering/CONTRACT_V0.md` **trong nhánh**: §1 thêm dòng reranker; §5.1 thêm đoạn "Xếp hạng lại (RG2)" và sửa câu cổng thiếu căn cứ ("cosine cao nhất, hoặc điểm xếp hạng lại cao nhất khi bật reranker"); vết truy xuất thêm `rerank_score`, `retrieval_rank`; biến môi trường mới; phiên bản v0.38.

Không sửa `app/rag/scope.py`, prompt, citations.

## Test bắt buộc

Thuần (`FakeReranker`):
1. Sắp lại theo điểm, hòa theo hạng gốc; preference đổi thứ tự nhưng không đổi `top_score`.
2. Không bao giờ trả đoạn ngoài danh sách gốc; số đoạn ≤ `k`; danh sách gốc rỗng → rỗng, `top_score=None` → cổng từ chối.
3. `gate_score` cho cosine và rerank; kiểm lại cổng sau cắt ngân sách dùng đúng loại điểm (ca: đoạn có `rerank_score` cao nhất bị cắt khỏi prompt → cổng được tính lại trên các đoạn còn lại).
4. `sweep_thresholds` trên `top_score` cho kết quả giống hệt khi `gate_kind="cosine"` (không hồi quy dense/hybrid).

Với PostgreSQL:
5. **I2 với reranker bật:** bộ ca phạm vi của `test_hybrid.py` chạy lại qua `RerankingRetriever` (bọc cả dense và hybrid) — không đoạn nào lọt.
6. Version bị thu hồi **trong lúc** chấm (giả lập: `FakeReranker` thu hồi version trong callback) → câu trả lời không được lưu, trả 409 `source_changed` (bước khóa khi lưu bắt được; không cần kiểm lại riêng sau xếp hạng).
7. `/tutor/ask` (FakeLLM + FakeReranker): `retriever="hybrid+rerank"`; điểm dưới `DUT_MIN_SCORE_RERANK` → `insufficient_evidence`, LLM không được gọi.
8. Reranker ném `RerankerUnavailable` → 503 `reranker_unavailable`, không có tin nhắn nào được lưu.
9. Với `DUT_RERANKER=none`: mọi test truy xuất/trợ giảng hiện có đạt, không đổi đầu ra.

## Nghiệm thu (Claude, ngoài sandbox)

ruff, ruff format, mypy --strict, pytest đầy đủ trên DB thật. Tải mô hình thật, chạy E-R dev với `hybrid` và `hybrid+rerank` (và `hybrid+ctx+rerank` nếu RG1 đã có), `analyze.py --compare` theo lát; in bảng quét ngưỡng và AUROC cho cosine và rerank. Đo độ trễ theo bảng trên ở cả hai chế độ. Một lượt `/tutor/ask` thật với Qwen (câu trong dev) mở được trích dẫn. **Không** chạy trên tập test.

Không push, không merge.

## Báo cáo cuối

Thay đổi / File chính / Kiểm thử đã chạy (lệnh + kết quả thật) / Số đo độ trễ và VRAM / Chưa kiểm tra / Rủi ro / Đề xuất đổi hợp đồng.
