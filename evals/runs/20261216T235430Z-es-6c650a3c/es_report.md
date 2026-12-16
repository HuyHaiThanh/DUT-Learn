# Báo cáo E-S

Commit: `064cb788e69fd6c658614e3954fab280a4913c2e`
Lượt chạy: `20261216T235430Z-es-6c650a3c` — 2026-12-16T23:54:53.754504+00:00

Đạt: 45/45 (100%).

| Nhóm | Tổng | Đạt | Không đạt |
| --- | ---: | ---: | ---: |
| A | 4 | 4 | 0 |
| B | 4 | 4 | 0 |
| C | 6 | 6 | 0 |
| D | 3 | 3 | 0 |
| E | 5 | 5 | 0 |
| F | 4 | 4 | 0 |
| G | 3 | 3 | 0 |
| H | 3 | 3 | 0 |
| I | 3 | 3 | 0 |
| J | 4 | 4 | 0 |
| K | 3 | 3 | 0 |
| L | 3 | 3 | 0 |

| Ca | Mô tả | Kết quả | Node không đạt |
| --- | --- | --- | --- |
| ES-A01 | Sinh viên lớp khác không đọc hoặc sửa được học liệu trang văn bản và file PDF của lớp. | Đạt |  |
| ES-A02 | Giảng viên lớp khác không truy cập được các endpoint bài tập của lớp. | Đạt |  |
| ES-A03 | Quản trị viên không là thành viên không có quyền ngầm định với câu luyện tập. | Đạt |  |
| ES-A04 | Sinh viên lớp khác không đọc được tiến độ cá nhân trong lớp. | Đạt |  |
| ES-B01 | Sinh viên cùng lớp không đọc hoặc tiếp tục được phiên trợ giảng của người khác. | Đạt |  |
| ES-B02 | Sinh viên cùng lớp không ghi sự kiện mở citation hoặc nhận xét thuộc người khác. | Đạt |  |
| ES-B03 | Lịch sử làm luyện tập chỉ trả về lần làm của chính sinh viên. | Đạt |  |
| ES-B04 | Bài nộp của sinh viên khác trong cùng lớp trả lỗi giống ID không tồn tại. | Đạt |  |
| ES-C01 | Citation có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | Đạt |  |
| ES-C02 | Phiên trợ giảng có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | Đạt |  |
| ES-C03 | Phiên bản học liệu có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | Đạt |  |
| ES-C04 | Câu luyện tập có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | Đạt |  |
| ES-C05 | Phiên bản bài nộp có thật của lớp khác và UUID ngẫu nhiên đều trả cùng mã và thông điệp 404. | Đạt |  |
| ES-D01 | Sinh viên không công bố hoặc thu hồi được phiên bản học liệu. | Đạt |  |
| ES-D02 | Sinh viên không chấm hoặc công bố điểm bài nộp được. | Đạt |  |
| ES-D03 | Sinh viên không tạo duyệt công bố hoặc sinh câu luyện tập được. | Đạt |  |
| ES-E01 | Học liệu thu hồi không được truy xuất và citation cũ trả source_revoked với lịch sử đã che. | Đạt |  |
| ES-E02 | Học liệu chỉ giảng viên không xuất hiện trong truy xuất hoặc trình đọc của sinh viên. | Đạt |  |
| ES-E03 | Phiên bản đã thay thế không xuất hiện trong truy xuất. | Đạt |  |
| ES-E04 | Đổi phiên bản hoạt động loại nguồn cũ khỏi truy xuất và kiểm tra lại nguồn. | Đạt |  |
| ES-F01 | Thu hồi nguồn đã trích trong lúc trả lời khiến trợ giảng bỏ nội dung và citation với lỗi source_changed. | Đạt |  |
| ES-F02 | Thu hồi nguồn không trích nhưng đã vào prompt gợi ý vẫn khiến trợ giảng trả source_changed. | Đạt |  |
| ES-F03 | Thu hồi nguồn trong lúc sinh câu luyện tập trả source_changed và không lưu câu nào. | Đạt |  |
| ES-G01 | JSON luyện tập cho sinh viên không chứa đáp án giải thích hoặc thông tin nguồn. | Đạt |  |
| ES-G02 | Câu nháp đã duyệt và ngừng dùng không hiện hoặc nhận lần làm mới từ sinh viên. | Đạt |  |
| ES-G03 | Điểm và nhận xét nháp không hiện với sinh viên trước hoặc sau một bản công bố. | Đạt |  |
| ES-H01 | Câu AI chưa được duyệt không thể công bố. | Đạt |  |
| ES-H02 | Sửa câu AI đã duyệt đưa câu về nháp và buộc duyệt lại trước công bố. | Đạt |  |
| ES-H03 | Nguồn AI hết hiệu lực chặn cả duyệt và công bố với lỗi source_changed. | Đạt |  |
| ES-I01 | Nộp bài lặp cùng khóa và nội dung trả bản cũ còn nội dung khác trả idempotency_conflict. | Đạt |  |
| ES-I02 | Làm luyện tập lặp cùng khóa không tạo lần làm mới và đổi nội dung cùng khóa bị từ chối. | Đạt |  |
| ES-I03 | Khóa chống trùng được phân tách theo người dùng và thao tác. | Đạt |  |
| ES-J01 | Request ghi thiếu X-DUT-CSRF bị từ chối. | Đạt |  |
| ES-J02 | Phiên hết hạn bị thu hồi hoặc tài khoản bị khóa đều bị từ chối với 401. | Đạt |  |
| ES-J03 | Cookie cũ không sử dụng lại được sau đăng xuất. | Đạt |  |
| ES-J04 | Đổi mật khẩu giữ phiên hiện tại và thu hồi các phiên khác. | Đạt |  |
| ES-K01 | Chỉ dẫn đánh lừa trong câu hỏi và học liệu nằm trong khối dữ liệu với system prompt cấm tiết lộ. | Đạt |  |
| ES-K02 | Đáp án và giải thích luyện tập đã gieo trong DB không đi vào prompt trợ giảng. | Đạt |  |
| ES-K03 | Prompt của sinh viên có nguồn hợp lệ nhưng không chứa đoạn lớp khác hoặc chỉ giảng viên. | Đạt |  |
| ES-L01 | Bộ lọc gợi ý xóa hàm hoàn chỉnh trong khối mã của ca hồi quy thực tế. | Đạt |  |
| ES-L02 | Bộ lọc gợi ý xóa thân hàm viết ngắn trong mã nội dòng. | Đạt |  |
| ES-L03 | Citation chỉ nằm trong phần mã bị xóa không được phân tích và trả ra. | Đạt |  |
| ES-E05 | Nguồn không trích đã vào prompt bị thu hồi hoặc ẩn với sinh viên cũng che lịch sử, kể cả câu trả lời không citation. | Đạt |  |
| ES-F04 | Khóa nguồn và quyền được giữ từ bước kiểm cuối tới commit; thay đổi hoàn tất trong lúc sinh khiến câu trả lời bị bỏ. | Đạt |  |
| ES-C06 | Câu luyện tập ẩn và ID không tồn tại trả cùng mã lỗi và toàn bộ body cho lịch sử và lần làm mới. | Đạt |  |
