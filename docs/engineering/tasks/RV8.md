# RV8 — Sửa lỗi sau rà soát trợ giảng, thực nghiệm EX01

Nguồn: Codex rà soát chỉ đọc ngày 17/12/2026 (pipeline trợ giảng, sinh câu hỏi, script thực nghiệm, số liệu tiến độ). Tech Lead đối chiếu mã và phân loại:

| Mục | Mức | Quyết định |
| --- | --- | --- |
| A. Cổng đủ căn cứ chạy trước `fit_prompt`; khi ngân sách bỏ chunk, có thể không còn chunk nào đạt ngưỡng mà vẫn gọi LLM | P2 | Sửa |
| B. LLM trả nội dung rỗng/toàn khoảng trắng được lưu `status=ok` | P2 | Sửa |
| C. `evals/ex01/benchmark.py` không kiểm `error` trong stream, không bắt buộc bản ghi `done=true`; lượt lỗi vẫn vào thống kê, tốc độ thiếu tính là 0 | P1 (số liệu luận văn) | Sửa. Run cũ `20261101-041858` đã kiểm: 12/12 ca có `eval_count` > 0, số liệu đã báo cáo không bị ảnh hưởng. |
| D. "VRAM đỉnh" chỉ là mẫu đo sau mỗi request | P1 (đặt tên số đo) | Sửa cách đo; Tech Lead chạy lại trên GPU thật và sửa REPORT |

## A. Cổng căn cứ sau ngân sách ngữ cảnh

`services/api/app/tutor/service.py`: sau `fit_prompt`, kiểm lại cổng trên các hit `used_in_prompt=True` (cosine lớn nhất của các hit đó so với cùng ngưỡng). Không còn hit đạt ngưỡng → không gọi LLM, kết quả giống nhánh hiện tại khi cổng không qua (`insufficient_evidence`, câu trả lời `INSUFFICIENT`, không có nguồn). Giữ nguyên hành vi khi không chunk nào bị bỏ.

- Nếu `RetrievalResult`/hit chưa có cosine từng hit, dùng trường sẵn có (đọc `retriever.py`); không đổi schema API.
- Test (pytest, LLM giả): hybrid, ngưỡng cao, chunk hạng 1 cosine thấp nằm vừa ngân sách, chunk hạng 2 cosine cao bị bỏ do ngân sách → `insufficient_evidence` và LLM không được gọi. Ca đối chứng: chunk còn lại đạt ngưỡng → gọi LLM như cũ.

## B. Câu trả lời rỗng

`services/api/app/rag/llm.py` `_parse`: `message.content` sau `strip()` rỗng → coi là phản hồi không hợp lệ (cùng nhánh lỗi hiện tại cho JSON sai, tức `LLMError` tương ứng). Áp dụng cho mọi lời gọi (trợ giảng và sinh câu hỏi luyện tập đều không chấp nhận nội dung rỗng).

- Test: client LLM với nội dung `""` và `"   "` → lỗi; tutor lưu `status=error`, không phát sinh sự kiện `question_asked` (theo cách hiện tại các lỗi LLM khác được xử lý). Kiểm cả đường OpenAI-compatible nếu có parser riêng.

## C. Benchmark EX01 chặt chẽ

`evals/ex01/benchmark.py`:

- `ask()`: bản ghi stream có khóa `error` → ném lỗi; kết thúc stream mà chưa có bản ghi `done: true` → ném lỗi.
- `main()`: bắt lỗi từng ca, ghi vào `generation.jsonl` với `"ok": false, "error": "<mô tả>"`; thống kê (p50/p95, tốc độ trung bình) chỉ tính lượt `ok`; tốc độ trung bình chỉ tính lượt có `gen_tok_per_s` (không quy `None` thành 0). `summary` ghi rõ `n_total`, `n_ok`, `n_failed` và mẫu số của từng chỉ số. Phép thử đồng thời cũng ghi lỗi thay vì làm hỏng cả run.
- Tách phần tính thống kê thành hàm thuần (vd. `summarize(results)`) để test không cần mạng.

## D. VRAM lớn nhất trong suốt phép đo

- Thêm bộ lấy mẫu nền (thread) gọi `nvidia-smi` theo chu kỳ (mặc định 0,2 s, đọc từ biến môi trường), chạy từ trước ca đầu tiên đến hết phép thử đồng thời; ghi `gpu_mem_max_observed_mib`, `gpu_sample_interval_s`, `gpu_samples`. Không có `nvidia-smi` → giá trị `null`, không lỗi.
- Đổi tên khóa cũ `gpu_mem_peak_mib`; mô tả trong docstring: "lớn nhất quan sát được ở chu kỳ lấy mẫu", không gọi là đỉnh tuyệt đối.

Test cho C, D: `evals/ex01/test_benchmark.py` (pytest, không mạng): giả `requests.post` trả stream có `error` → lượt bị đánh dấu lỗi; thiếu `done` → lỗi; `summarize` bỏ lượt lỗi khỏi p50/p95 và trung bình, không chia cho 0 khi không có lượt `ok`; bộ lấy mẫu với hàm đo giả trả chuỗi giá trị → max đúng, `None` được bỏ qua.

## Ràng buộc chung

- Không đổi API công khai/hợp đồng. Thông báo cho người dùng tiếng Việt; mã tiếng Anh.
- Không sửa `evals/ex01/REPORT.md` và không chạy benchmark thật (Tech Lead chạy trên GPU).
- Chạy test không cần DB nếu sandbox cho phép; ghi rõ test nào đã chứng minh thất bại trên mã cũ và phần chưa chạy.
