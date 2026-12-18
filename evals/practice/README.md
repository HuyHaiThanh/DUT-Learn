# Tỉ lệ bản nháp câu luyện tập AI bị loại (practice-v2)

`measure_drop.py` lấy các đoạn văn bản đã công bố của một học liệu trong CSDL phát triển (cùng điều kiện với API sinh câu: `kind = text`, từ 60 token), chọn đều theo thứ tự, gọi mô hình đang cấu hình với đúng prompt và tham số của máy chủ (`temperature=0`, `seed=42`), rồi ghi lý do từng bản nháp được giữ hoặc bị `parse_generated` loại.

```powershell
cd services/api; uv run python ../../evals/practice/measure_drop.py --count 40
```

Kết quả thô (có nội dung học liệu) nằm trong `evals/runs/` (bị Git bỏ qua); chỉ số đếm được đưa vào báo cáo. `test_measure_drop.py` chỉ kiểm bộ phân loại lý do, không đo chất lượng mô hình.

Lý do: `kept`, `insufficient` (mô hình trả `KHONG_DU_CAN_CU`), `not_json`, `schema`, `explanation_position_ref` (giải thích nhắc số thứ tự/chữ cái phương án), `option_position_ref`, `option_cross_ref` ("tất cả các phương án trên"…), `option_letter_combo` ("A và B đều đúng"), `duplicate_options` (hai phương án chỉ đảo thứ tự từ).

## Lượt 18/12/2026

`qwen2.5:7b-instruct` (Q4_K_M, Ollama), 40 đoạn trải đều 200 trang của "Giáo trình Lập trình căn bản":

| Lý do | Số bản nháp |
| --- | --- |
| Giữ | 38 (95%) |
| Giải thích nhắc số thứ tự phương án | 1 |
| Hai phương án trùng nghĩa (đảo từ) | 1 |
| Phương án tham chiếu phương án khác (RV22) | 0 |

Thời gian trung vị 3,5 giây/bản nháp. Rà tay 38 bản giữ lại tìm phương án tham chiếu phương án khác mà bộ lọc bỏ sót: không có (các trùng khớp từ khóa đều là phương án tự đứng được, ví dụ "Không có bước tiếp theo"). Đây là một lượt trên một học liệu, không phải ước lượng cho mọi học liệu; mọi bản nháp AI vẫn phải được giảng viên duyệt.
