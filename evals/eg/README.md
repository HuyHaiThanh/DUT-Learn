# E-G — chất lượng câu trả lời (RG3)

Đo phía sinh câu trả lời cho từng cấu hình truy xuất, chấm mù bởi người. Tầng truy xuất đo riêng bằng E-R (`evals/er/analyze.py`: Hit@5, MRR@10, CP@5).

## Tệp câu hỏi

`data/evals/dev/eg_dev_*.json` và `data/evals/test/eg_test_v1.json` (bị Git bỏ qua, không bao giờ vào repo):

```json
{"e_g": [{"id": "G01", "question": "...", "answerable": true, "accepted_pages": [57],
          "key_points": ["ý 1", "ý 2"], "wording": "paraphrase", "code": "no"},
         {"id": "N01", "question": "...", "answerable": false}]}
```

Tập test chỉ chạy khi mã băm khớp `evals/test_lock.json` (T18). Chọn cấu hình, ngưỡng và prompt trên dev **trước**; mỗi cấu hình chạy test một lần.

## Quy trình

1. **Sinh câu trả lời**, mỗi cấu hình một lần khởi động API (cấu hình do biến môi trường của API quyết định):

   ```powershell
   # Đặt DUT_EVAL_EMAIL, DUT_EVAL_PASSWORD trong shell, không lưu vào tệp.
   uv run --project services/api python evals/eg/run_eg.py --base-url http://127.0.0.1:8000 `
     --class-id <UUID> --config hybrid --prompt-version answer-v2 --split test
   ```

   `--config` phải đúng nhãn `retriever` mà API trả (`dense`, `hybrid`, `hybrid+ctx`, `hybrid+rerank`…); lệch thì dừng. Câu lỗi không tự thử lại: chạy lại cả lượt trước khi chấm.

2. **Tạo phiếu mù** gộp các cấu hình:

   ```powershell
   python evals/eg/blind.py make --questions <eg.json> --runs <run_dense> <run_hybrid> --seed <số> --out evals/runs/<id>-blind1
   ```

   Mở `sheet.csv` (UTF-8, mở được bằng Excel; khi lưu chọn "CSV UTF-8"; phiếu lưu với dấu `;` theo thiết lập vùng tiếng Việt vẫn đọc được). Ô trả lời bắt đầu bằng `=`, `+`, `-`, `@` có một ký tự rỗng vô hình phía trước để Excel không biến thành công thức; đừng xóa ký tự đó và không sửa các cột nội dung. **Không mở `key.json` trước khi chấm xong.** Phiếu không có tên cấu hình, mô hình, thời gian.

3. **Chấm** theo `RUBRIC.md`, điền bốn cột:

   | Cột | Giá trị | Áp dụng |
   | --- | --- | --- |
   | `dung_du` | 0–4 | câu trả lời được; câu bị từ chối chấm 0; câu không trả lời được để trống |
   | `ho_tro` | `có`, `một phần`, `không`, `không có trích dẫn` | mọi câu không bị từ chối |
   | `bia` | 0/1 — có nhận định không có trong nguồn nào | mọi câu không bị từ chối |
   | `ghi_chu` | một dòng quan sát | tùy chọn, nên ghi với câu sai |

   Từ chối (`[Trợ giảng từ chối: thiếu căn cứ]`) lấy từ trạng thái câu trả lời, người chấm không phải đánh dấu.

4. **Mở khóa và tính số:**

   ```powershell
   python evals/eg/blind.py score --questions <eg.json> --sheet <dir>/sheet.csv --key <dir>/key.json
   ```

   Ghi `score.json` (theo cấu hình và lát `textbook`/`paraphrase`/`code_yes`/`code_no`: điểm trung bình + CI bootstrap, tỷ lệ đạt ≥ 3, tỷ lệ nguồn hỗ trợ, tỷ lệ bịa, từ chối đúng/nhầm; mỗi cặp cấu hình: bootstrap theo cặp, McNemar chính xác, thắng/hòa/thua) và `items.jsonl`. Phiếu có nội dung bị sửa (ngoài các cột chấm) thì bị từ chối.

5. **Chấm lại sau 3 ngày (K10):** `make` lần hai với seed khác trên cùng các run, chấm lại rồi:

   ```powershell
   python evals/eg/blind.py agreement --sheets <a>/sheet.csv <b>/sheet.csv --keys <a>/key.json <b>/key.json
   ```

   Báo % trùng khớp, kappa có trọng số tuyến tính (thang 0–4), kappa của `ho_tro` và `bia`, danh sách bất đồng.

6. **Lỗi theo tầng:** chạy truy xuất trên đúng các câu E-G rồi ghép với kết quả chấm:

   ```powershell
   python evals/eg/to_er.py --questions <eg.json> --out <eg_as_er.json>
   cd services/api; uv run python -m app.rag.retriever --class-id <UUID> --user-email <email> --questions <eg_as_er.json> --k 10 --out ../../evals/runs/<id>-er-hybrid --retriever hybrid
   cd ../..; python evals/eg/layers.py --questions <eg.json> --items <dir>/items.jsonl --config hybrid --trace evals/runs/<id>-er-hybrid
   ```

   Tầng sớm nhất có bằng chứng hỏng: `retrieve` → `rank`/`rerank` → `threshold` → `generate` → `cite`, hoặc `unknown`. Vết E-R không có ngân sách prompt nên không tách được tầng `budget`; đoạn bị cắt khỏi prompt được tính vào `generate` (giới hạn đã biết).

## Lệch so với brief RG3

- Bỏ cột `refusal_ok` của người chấm: từ chối đúng/nhầm tính từ trạng thái `insufficient_evidence` của câu trả lời, tất định hơn và bớt việc chấm.
- Hash phiếu tính trên các cột nội dung (không tính cột chấm), vì người chấm phải sửa tệp.
- Chưa làm judge LLM phụ (mục tùy chọn).
