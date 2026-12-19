---
paths:
  - "apps/web/**"
---

# Frontend

- Mọi chữ hiển thị cho người dùng bằng tiếng Việt; mã và tên biến bằng tiếng Anh.
- Quy tắc giao diện đã chốt nằm ở hợp đồng §8 (RV11, RV12, RV34–RV36). Đọc trước khi đổi luồng lỗi, làm mới hoặc trạng thái rỗng.
- Giao diện không tự quyết quyền: ẩn nút chỉ là tiện lợi, máy chủ vẫn phải từ chối. Không dựa vào dữ liệu mà API không được phép trả (ví dụ đáp án trước khi nộp).
- Component lấy từ shadcn/ui (tra MCP `shadcn`); dựng màn hình mới theo skill `frontend-design`.
- Xong một màn hình: `npm run lint`, `npm run typecheck`, `npm test`, rồi skill `ui-check` (1280 px và 360 px, bàn phím, console sạch). E2E ở `apps/web/e2e/`, gồm `09-permissions` và `10-a11y`.
