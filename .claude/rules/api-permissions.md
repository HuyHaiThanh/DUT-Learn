---
paths:
  - "services/api/app/**"
  - "services/api/tests/**"
  - "services/api/alembic/**"
---

# Backend: quyền, truy xuất và dữ liệu

Nguồn sự thật là `docs/engineering/CONTRACT_V0.md`. Đọc mục liên quan trước khi sửa; không suy từ trí nhớ.

- **Quyền ở máy chủ, qua hàm trung tâm** (`deps.py`, `auth/policy.py`; hợp đồng §4). Không viết lại kiểm quyền trong router. Không có quyền → 404 (không lộ tồn tại); thiếu vai trò trên lớp đã biết → 403. Admin không mặc nhiên đọc được nội dung học thuật.
- **Truy xuất (I2, §4):** mọi đoạn đưa vào prompt phải qua `scoped_chunks`: version đang active, `published`, đúng lớp, người hỏi là thành viên, sinh viên chỉ thấy `visibility=students`.
- **Kiểm lại trước khi trả (I4, §5.1):** mọi version đã vào prompt được kiểm lại trong cùng transaction với bước ghi, theo đúng thứ tự khóa; nguồn đổi → 409 `source_changed`, không lưu.
- **Luyện tập (I5, I6, §5.2, §5.4):** sinh viên không nhận `answer_key`/`explanation` trước khi nộp; câu `origin=ai` phải qua `approved` trước `published`.
- **Chống trùng (I7, §5.2):** cùng khóa và cùng payload trả kết quả cũ; khác payload → 409.
- Thay đổi chạm quyền hoặc truy xuất **phải có test quyền**, và test đó phải đỏ trên mã cũ. Đổi schema/API/quyền thì cập nhật hợp đồng trong cùng commit.
- Model đổi thì kèm migration Alembic; CI chạy `alembic check`.
- `assert` trong `app/` chỉ để thu hẹp kiểu sau `db.get()`, không bao giờ dùng để kiểm quyền (ruff `S101` đang được bỏ qua vì lý do này).
- Trước khi merge nhánh chạm phần này: gọi subagent `permission-reviewer`.
