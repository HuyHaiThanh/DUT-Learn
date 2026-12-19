# RG3 — Bộ chạy E-G, chấm mù và chỉ số tách tầng truy xuất / sinh câu trả lời

- Nhánh `feat/RG3-eval-layers`, worktree `D:\Documents\DUT_LEARN\wt\RG3`, tạo từ `main`. Chỉ sửa `evals/` và (một hàm thuần) `services/api/app/rag/retriever.py`. Chạy song song RG1/RG2 được.
- Căn cứ: hợp đồng §5.1 (vết truy xuất, chỉ số E-R khóa ở RV13, E-G temperature 0 seed 42); kế hoạch v3 §6 và K4–K10 (chấm mù, McNemar, bootstrap, error tree).
- Mục đích: T24 cần một bộ chạy E-G tái tạo được cho **mọi** cấu hình (dense, hybrid và các cấu hình bổ sung của RG1/RG2). **Không cắt** (khác RG1/RG2): nếu RG1/RG2 bị bỏ, RG3 vẫn dùng cho dense và hybrid.
- Không đổi schema, không đổi API, không thêm dependency (thống kê tự viết như `analyze.py`).

## Vấn đề

Đo hiện tại mạnh ở tầng truy xuất (Hit@5, MRR@10, lát `wording`/`code`, bootstrap theo cặp) nhưng chưa có:
1. chỉ số **độ chính xác ngữ cảnh** — trong các đoạn đưa vào prompt có bao nhiêu là nhiễu (tầng rerank);
2. bộ chạy E-G sinh câu trả lời theo cấu hình, có hồ sơ chạy và **phiếu chấm mù**;
3. cách tách lỗi sinh câu trả lời (bịa, trích dẫn không hỗ trợ) khỏi lỗi truy xuất.

## Thiết kế

### 1. Độ chính xác ngữ cảnh (thuần, tất định)

`context_precision(spans, accepted_pages, k) -> float | None` đặt cạnh `first_relevant_rank` trong `app/rag/retriever.py` (một định nghĩa duy nhất, dùng chung cho runner và `analyze.py`):
- `rel_i = 1` nếu đoạn hạng `i` (≤ k) có khoảng trang giao `accepted_pages` (cùng quy tắc RV13).
- `CP@k = Σ_i (precision@i · rel_i) / Σ_i rel_i`; không có đoạn liên quan trong top-k → `0.0`. Câu không trả lời được → `None` (không vào mẫu số).
- `analyze.py`: thêm `cp5` vào `summarise` và `--compare` (bootstrap theo cặp như Hit@5). Định nghĩa ghi vào hợp đồng trong nhánh **trước** khi có tập test.

### 2. Bộ chạy E-G (`evals/eg/run_eg.py`)

- Gọi API thật như `evals/hint/run_hint.py` (đăng nhập bằng `DUT_EVAL_EMAIL`/`DUT_EVAL_PASSWORD` từ shell, không lưu thông tin đăng nhập), `mode=answer`, `material_id`/`page_index` = null, mỗi câu một phiên mới.
- Đầu vào: tệp câu hỏi E-G (định dạng ở dưới) + `--config <nhãn>`. Cấu hình do biến môi trường của tiến trình API quyết định, nên **mỗi cấu hình một lần khởi động API**. Runner từ chối chạy tiếp (dừng, ghi lỗi) nếu `retriever` trả về khác `--config`.
- Ghi `evals/runs/<YYYYMMDD-HHMM>-eg-<config>/`:
  - `answers.jsonl`: id, status, answer, citations (ordinal, trang, excerpt), limitation, retriever, model, latency, request_id;
  - `run.json`: hash tệp câu hỏi, config, commit + cờ dirty, model, prompt_version (nhập tay như `run_hint.py`), thời điểm.
- Không tự thử lại khi lỗi; lỗi ghi `status=error` với mã lỗi, báo riêng.
- Cùng phút UTC chạy lại thì dừng, không ghi đè (như `run_hint.py`).

Định dạng câu hỏi E-G (`data/evals/<split>/eg_*.json`, không commit):

```json
{"e_g": [{"id": "G01", "question": "...", "accepted_pages": [57], "answerable": true,
          "key_points": ["ý 1", "ý 2"], "wording": "paraphrase", "code": "no"}]}
```

`key_points` là các ý cần có (đáp án chuẩn ở mức ý); câu không trả lời được có `answerable=false`, `key_points=[]`.

### 3. Phiếu chấm mù (`evals/eg/blind.py`)

- `blind.py make --runs <dir1> <dir2> ... --questions <file> --seed <int> --out <dir>`:
  - Kiểm mọi run cùng hash tệp câu hỏi, cùng tập id; lệch → dừng.
  - Mỗi (câu, cấu hình) thành một mục, xáo bằng `seed`, gán mã mục ngẫu nhiên. Phiếu `sheet.csv` (UTF-8 có BOM để mở bằng Excel) có: mã mục, câu hỏi, `key_points`, câu trả lời, các trích dẫn kèm trang và excerpt, và các cột trống để chấm. **Không** có nhãn cấu hình, model, thời gian.
  - `key.json` (ánh xạ mã mục → id câu, cấu hình) ghi riêng, kèm hash của `sheet.csv`. Người chấm không mở `key.json` trước khi chấm xong.
- Cột chấm (rubric khóa cùng tập test, ví dụ mốc ghi trong `evals/eg/RUBRIC.md`):
  - `correct` 0–4: mức đúng và đủ so với `key_points`;
  - `support` `có | một phần | không | không có trích dẫn`: các trích dẫn có thật sự hỗ trợ các nhận định không;
  - `refusal_ok` `đúng | nhầm | —`: câu không trả lời được bị từ chối đúng; câu trả lời được bị từ chối nhầm;
  - `hallucination` 0/1: có nhận định không có trong nguồn nào;
  - `note`: một dòng quan sát mở (K8).
- `blind.py score --sheet <csv> --key <json>`: kiểm hash phiếu khớp `key.json`, mở khóa, tính theo cấu hình và theo lát `wording`/`code`:
  - trung bình `correct` + CI bootstrap theo câu (10.000 lần, seed 42);
  - tỷ lệ `support=có`, tỷ lệ `hallucination`;
  - từ chối đúng / từ chối nhầm;
  - so cặp cấu hình: bootstrap theo cặp trên `correct`, **McNemar chính xác** trên `correct ≥ 3` và trên từ chối, bảng thắng/hòa/thua.
- Chấm lại sau 3 ngày (K10): `blind.py make` lần hai với seed khác trên cùng các run; `score --agreement <sheet1> <sheet2>` tính % đồng thuận và kappa có trọng số cho thang 0–4.

### 4. Bảng lỗi theo tầng (`evals/eg/layers.py`)

Ghép `trace.jsonl` của E-R (cùng cấu hình, cùng câu) với kết quả chấm, gán tầng **sớm nhất có bằng chứng hỏng** theo K8, thêm tầng `rerank`: `retrieve` (không có trang đúng trong top-N ứng viên) → `rerank` (có trong ứng viên nhưng ngoài top-k) → `budget` (trong top-k nhưng `used_in_prompt=false`) → `threshold` (bị cổng từ chối dù có trang đúng) → `generate` (`correct ≤ 2` dù nguồn đúng đã vào prompt) → `cite` (`support ≠ có` dù câu trả lời đúng); cho phép `unknown`. Xuất bảng đếm theo cấu hình. `retrieve`/`rerank` chỉ phân biệt được khi trace có `retrieval_rank` (RG2); không có thì gộp thành `retrieve`.

### 5. Judge phụ (tùy chọn, làm sau cùng nếu còn thời gian)

`evals/eg/judge_support.py`: với mỗi câu trả lời `ok`, tách câu theo dấu `[n]`, hỏi Qwen (temperature 0, seed 42, prompt `support-judge-v1` cố định trong file) "đoạn nguồn có hỗ trợ câu này: có/một phần/không". So với cột `support` do người chấm trên **dev**, tính kappa. Ghi rõ trong báo cáo: Qwen chấm câu trả lời của chính Qwen có thiên lệch tự đánh giá cao; kappa < 0,6 thì không dùng số của judge trong quyển. Không chạy judge trên test trước khi người chấm xong.

## Phạm vi file

- `evals/eg/run_eg.py`, `evals/eg/blind.py`, `evals/eg/layers.py`, `evals/eg/judge_support.py` (tùy chọn), `evals/eg/README.md`, `evals/eg/RUBRIC.md` (khung; người thực hiện điền ví dụ mốc), test `evals/eg/test_*.py`.
- `evals/er/analyze.py` (cp5), `services/api/app/rag/retriever.py` (chỉ thêm `context_precision` và in CP@5 ở `run_questions`).
- `docs/engineering/CONTRACT_V0.md` **trong nhánh**: §5.1 thêm định nghĩa CP@k cạnh chỉ số E-R; phiên bản v0.39.
- `scripts/check.ps1` đã chạy test `evals/` (RV13) — chỉ cần test mới nằm đúng chỗ.

## Test bắt buộc

1. `context_precision`: ca tay với hạng đúng ở 1, 3; không có đoạn đúng; đoạn trải hai trang; câu không trả lời được → `None`.
2. `blind.py make`: phiếu không chứa chuỗi nhãn cấu hình, model, request_id; cùng seed → cùng phiếu; hash tệp câu hỏi lệch giữa các run → dừng.
3. `blind.py score`: phiếu bị sửa sau khi tạo (hash lệch) → dừng; McNemar chính xác khớp giá trị tính tay trên bảng 2×2 nhỏ; bootstrap theo cặp tất định với seed.
4. `layers.py`: mỗi tầng có một ca tổng hợp gán đúng; thiếu `retrieval_rank` → không xuất tầng `rerank`.
5. `run_eg.py` với API giả (server HTTP cục bộ trong test, như `test_run_hint.py`): `retriever` lệch `--config` → dừng; không ghi mật khẩu vào bất kỳ tệp nào; lỗi HTTP ghi `status=error`, không thử lại.

## Nghiệm thu (Claude, ngoài sandbox)

`./scripts/check.ps1` đạt. Chạy thật `run_eg.py` trên bộ E-G **dev** với `dense` và `hybrid` (Qwen thật), `blind.py make`, Claude điền thử 3 dòng phiếu để kiểm `score` chạy hết đường (xóa sau, không dùng làm kết quả). `analyze.py` in CP@5 cho run dev T16 hiện có. **Không** chạy trên tập test.

Không push, không merge.

## Báo cáo cuối

Thay đổi / File chính / Kiểm thử đã chạy (lệnh + kết quả thật) / Chưa kiểm tra / Rủi ro / Đề xuất đổi hợp đồng.
