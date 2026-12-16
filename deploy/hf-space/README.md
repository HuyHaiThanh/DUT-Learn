---
title: DUTLearn Demo
emoji: 📘
colorFrom: blue
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

Bản demo DUTLearn — nền tảng học tập tích hợp trợ giảng AI (đồ án tốt nghiệp).

- Học liệu thí điểm: *Giáo trình Lập trình căn bản*, VOER, giấy phép CC BY 3.0.
- Bản demo dùng mô hình ngôn ngữ qua API tương thích OpenAI để chạy không cần GPU;
  kết quả thực nghiệm của đồ án đo trên Qwen2.5-7B chạy cục bộ qua Ollama.
- Tài khoản demo được cấp riêng; không có dữ liệu sinh viên thật.

## Đóng gói học liệu

Từ gốc repo chạy `./deploy/hf-space/build_space.ps1 -Out <thư-mục-ngoài-repo>`.
Cần `uv sync --frozen` tại `services/api` và DB nguồn qua `DUT_DATABASE_URL`
(trong môi trường hoặc `services/api/.env`); `DUT_DATA_DIR` chỉ tới dữ liệu nguồn.
Dừng mọi ghi/công bố/thu hồi trên nguồn trong suốt quá trình xuất.

Script không chép nguyên `data/materials`. Chỉ xuất file của version đang là
`active_version_id`, có trạng thái `published`, học liệu `visibility=students`
và thuộc lớp `open`. Dùng `-Classes @('<UUID-lớp-1>', '<UUID-lớp-2>')` để giới hạn
thêm theo ID lớp. Không truyền thì lấy mọi lớp mở. Mỗi học liệu phải có
`license_note` không rỗng; thiếu giấy phép thì từ chối xuất. Danh sách đã chép
in tiêu đề và giấy phép để người đóng gói kiểm tra quyền sử dụng.

Đích không được ở trong repo, chứa repo, là gốc ổ hoặc thư mục người dùng;
đường dẫn chứa junction/liên kết bị từ chối. Đích mới/rỗng được gắn dấu
`.dutlearn-space`; lần chạy lại chỉ dọn thư mục có dấu hợp lệ, giữ `.git`.
Không đặt dữ liệu riêng trong thư mục đầu ra này.
