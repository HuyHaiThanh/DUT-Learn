# Con trỏ trong C

Con trỏ trong C là biến lưu địa chỉ của một đối tượng. Toán tử & lấy địa chỉ của biến, còn toán tử * truy cập giá trị tại địa chỉ mà con trỏ đang giữ. Khi cho con trỏ trỏ tới một biến số nguyên hợp lệ, việc ghi qua con trỏ sẽ thay đổi chính biến đó. Kiểu con trỏ phải phù hợp với kiểu của đối tượng được truy cập.

Trước khi đọc hoặc ghi qua con trỏ, người lập trình cần biết đối tượng đích còn tồn tại và địa chỉ có hợp lệ hay không. Con trỏ NULL biểu thị việc chưa trỏ tới đối tượng; không được giải tham chiếu NULL. Một địa chỉ từng hợp lệ có thể không còn dùng được sau khi vùng nhớ được giải phóng hoặc biến cục bộ kết thúc thời gian sống.

Khi truyền địa chỉ một biến cho hàm, hàm có thể thay đổi giá trị biến của nơi gọi thông qua con trỏ. Hãy phân biệt địa chỉ được lưu trong con trỏ với giá trị của đối tượng đích. Có thể tự kiểm tra bằng cách vẽ hai ô nhớ: một ô chứa địa chỉ và một ô chứa giá trị số nguyên. Các đoạn này do nhóm kiểm thử viết mới cho dữ liệu giả lập.
