# UX9 — Hướng dẫn lần đầu và hoàn thiện trước đóng băng (27/12/2026)

- Nhánh `feat/UX9-onboarding-polish` từ `main` sau UX8. Không migration, không đổi API.
- Chung: xem [UX.md](UX.md).

## 1. Hướng dẫn lần đầu

- Tour 3–4 bước theo vai trò, hiện lần đầu đăng nhập (cờ trong `localStorage` theo user id), bỏ qua được, mở lại từ menu "?" → "Xem hướng dẫn".
  - Sinh viên: trang chủ (việc hôm nay) → trang lớp (chương, trạng thái) → trình đọc (bôi đen để hỏi, nguồn [n]) → Hỏi đáp.
  - Giảng viên: Việc cần xử lý → tải học liệu nhiều tệp → AI đề xuất câu luyện tập và duyệt → bảng điểm.
  - Admin: người dùng → lớp → nhập CSV.
- Tự viết (popover Radix neo vào phần tử có `data-tour`), không thêm thư viện; focus vào bước, Esc đóng, có "Bước 2/4".

## 2. Rà toàn bộ giao diện

- Mỗi màn hình mới ở UX1–UX8: 1280 px, 768 px, 360 px; chỉ bàn phím; axe không lỗi nghiêm trọng (`@axe-core/playwright` đã có); chế độ tối; trạng thái rỗng, lỗi, đang tải.
- Thống nhất câu chữ (động từ cho nút, cách viết ngày giờ `dd/MM HH:mm`, "học liệu" thay vì "tài liệu" trong giao diện).
- Kích thước bundle: ghi trước/sau trong `RUN_DEV.md`; tách chunk nếu trang đầu vượt 300 KB gzip.

## 3. E2E

Cập nhật bộ Playwright của T26 cho luồng mới: sinh viên (trang chủ → đọc → bôi đen hỏi → hỏi giảng viên → nộp bài có tệp → phiên luyện tập), giảng viên (đăng thông báo → trả lời câu hỏi → chấm, bình luận → xuất bảng điểm), admin (nhập CSV). Chạy trên DB thật với LLM giả cho phần trợ giảng, ghi rõ trong báo cáo.

## Nghiệm thu

`check.ps1` xanh, E2E xanh, ảnh 360 px của từng màn mới trong `RUN_DEV.md`. Sau task này **đóng băng chức năng** (28/12): chỉ sửa lỗi.
