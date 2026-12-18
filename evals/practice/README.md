# Bản nháp câu luyện tập AI: tỉ lệ bị loại và cách viết (practice-v2)

`measure_drop.py` lấy các đoạn văn bản đã công bố của một học liệu trong CSDL phát triển (cùng điều kiện với API sinh câu: `kind = text`, từ 60 token), **mặc định chỉ trong các chương dev** của `evals/manifest.json` (`--all-chapters` để lấy cả chương test, không dùng khi chỉnh prompt/bộ lọc), chọn đều theo thứ tự, gọi mô hình đang cấu hình với đúng prompt và tham số của máy chủ (`temperature=0`, `seed=42`), rồi ghi lý do từng bản nháp được giữ hoặc bị `parse_generated` loại.

```powershell
cd services/api; uv run python ../../evals/practice/measure_drop.py --count 40
```

Kết quả thô (có nội dung học liệu) nằm trong `evals/runs/` (bị Git bỏ qua); chỉ số đếm được đưa vào báo cáo. `test_measure_drop.py` chỉ kiểm bộ phân loại lý do, không đo chất lượng mô hình.

Lý do: `kept`, `insufficient` (mô hình trả `KHONG_DU_CAN_CU`), `not_json`, `schema`, `explanation_position_ref` (giải thích nhắc số thứ tự/chữ cái phương án), `option_position_ref`, `option_cross_ref` ("tất cả các phương án trên"…), `option_letter_combo` ("A và B đều đúng"), `duplicate_options` (hai phương án chỉ đảo thứ tự từ). Tóm tắt còn đếm `kept_referring_to_passage`: bản giữ lại có câu hỏi/giải thích vẫn nhắc "đoạn" mà sinh viên không thấy (sau bước chuẩn hóa của bộ phân tích; "đoạn mã", "đoạn chương trình" không tính).

## Lượt 18/12/2026 (RV41, cả chương test — không dùng để chỉnh)

Lượt đầu chọn 40 đoạn trải đều cả 200 trang, gồm cả chương test: 38 giữ (95%), 1 giải thích nhắc số thứ tự, 1 phương án trùng; 0 phương án tham chiếu phương án khác. Từ RV46 script mặc định chỉ dùng chương dev; số của lượt này chỉ giữ làm lịch sử.

## Lượt 19/12/2026 (RV46, chương dev)

`qwen2.5:7b-instruct` (Q4_K_M, Ollama), 40 đoạn trải đều các chương dev, `temperature=0`, `seed=42`:

| Cấu hình | Giữ | Lý do loại | Câu hỏi nhắc "đoạn" | Giải thích nhắc "đoạn" |
| --- | --- | --- | --- | --- |
| `practice-v2` | 33 (82,5%) | 4 trùng phương án, 2 giải thích nhắc vị trí, 1 "A và B" | 12/33 | 28/33 |
| prompt thêm câu "sinh viên không thấy đoạn…" | 34 (85%) | 5 trùng, 1 nhắc vị trí | 13/34 | 30/34 |
| `practice-v2` + chuẩn hóa trong bộ phân tích (RV46) | 33 (82,5%) | như dòng đầu | 0/33 | 0/33 |

Thêm chỉ dẫn vào prompt không đổi hành vi của mô hình 7B nên không giữ; bộ phân tích đổi "theo đoạn học liệu", "trong đoạn", "đoạn văn"… thành "học liệu" (giữ "đoạn mã", "đoạn chương trình"), và kết quả lượt làm đã có link về đúng đoạn nguồn (RV45). Câu hỏi kiểu "Học liệu đề cập đến nội dung nào?" vẫn có thể xuất hiện; giảng viên vẫn duyệt từng câu. Trung vị 2,4 giây/bản nháp.
