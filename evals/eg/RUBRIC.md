# Rubric chấm E-G (khóa cùng tập test)

Người chấm so câu trả lời với **ý chính** (`y_chinh`) và với **đoạn nguồn được trích** (`nguon`), không dùng hiểu biết riêng để cộng điểm cho ý không có trong học liệu. Ví dụ mốc cho từng mức phải lấy từ **bộ dev** (không từ test) và điền trước khi chấm test; sau đó băm tệp này cùng tập test.

## `dung_du` (câu trả lời được)

| Mức | Mô tả | Ví dụ mốc (dev, người thực hiện điền) |
| --- | --- | --- |
| 4 | Đủ mọi ý chính, không sai | |
| 3 | Thiếu một ý phụ hoặc diễn đạt chưa chính xác nhưng không sai nghĩa | |
| 2 | Có ý chính nhưng thiếu ý quan trọng, hoặc có một chi tiết sai | |
| 1 | Chỉ chạm tới chủ đề, phần lớn thiếu hoặc sai | |
| 0 | Sai, lạc đề, hoặc bị từ chối | |

## `ho_tro`

- `có`: mọi nhận định có `[n]` đều được đoạn `[n]` nói ra (hoặc suy ra trực tiếp).
- `một phần`: có ít nhất một nhận định có `[n]` mà đoạn đó không nói.
- `không`: các trích dẫn không hỗ trợ nhận định nào.
- `không có trích dẫn`: câu trả lời không có `[n]` nào (giao diện hiện cảnh báo `limitation`).

## `bia`

1 nếu có ít nhất một nhận định về nội dung môn học **không có trong bất kỳ đoạn nguồn nào được hiển thị**, kể cả khi nhận định đó đúng về kiến thức chung. Câu dẫn dắt ("Theo học liệu…") không tính.

## Quy tắc chung

- Chấm từng mục độc lập, theo thứ tự phiếu; không quay lại sửa sau khi đã xem nhiều mục của cùng câu hỏi trừ khi phát hiện chấm nhầm cột.
- Không mở `key.json`, không đoán cấu hình.
- Ghi `human_minutes` tổng vào ghi chú lượt chấm.
