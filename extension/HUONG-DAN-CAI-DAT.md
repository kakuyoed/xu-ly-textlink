# Kiểm tra textlink báo: tiện ích Chrome

Tiện ích chạy hoàn toàn trên máy người dùng: mở từng bài báo, tìm link về website kiểm tra, đề xuất GIỮ / XÓA LINK / KIỂM TRA LẠI, lập danh sách "Link báo cần xóa" và "Textlink cần bù". Không cần máy chủ, không cần tài khoản, không gửi dữ liệu đi đâu ngoài việc tải các bài báo và trang đích.

## Cài đặt (Chrome hoặc Cốc Cốc / Edge trên máy tính)

1. Tải file `kiem-tra-textlink-bao-v1.2.0.zip` và giải nén vào một thư mục cố định (ví dụ `Documents\kiem-tra-textlink-bao`). Đừng xóa thư mục này sau khi cài.
2. Mở Chrome, gõ `chrome://extensions` vào thanh địa chỉ.
3. Bật **Chế độ dành cho nhà phát triển** (Developer mode) ở góc trên bên phải.
4. Bấm **Tải tiện ích đã giải nén** (Load unpacked), chọn thư mục vừa giải nén (thư mục chứa file `manifest.json`).
5. Bấm biểu tượng mảnh ghép trên thanh công cụ, ghim **Kiểm tra textlink báo**. Bấm biểu tượng để mở công cụ trong một tab riêng.

Chrome có thể hiện thông báo "Tắt tiện ích ở chế độ nhà phát triển": bấm đóng là được.

## Dùng thế nào

1. **Lượt kiểm tra mới**: nhập domain website (vd `techsouth.vn`). Công cụ tự đọc website và kế hoạch để điền *từ khóa chủ đề chính* và *từ khóa cùng ngành*. Xem lại, sai thì sửa.
2. Dán (hoặc chọn file .xlsx/.csv) **kế hoạch đã gửi đối tác**: cột STT, Mô tả trước, Từ khóa, Mô tả sau, Dofollow, URL đích, Số link.
3. Dán **danh sách link đối tác đã đi**: cột ###, LINK, QUẢNG CÁO.
4. Bấm **Bắt đầu kiểm tra**. Giữ tab mở trong lúc chạy (có thể chuyển sang tab khác). Có nút Tạm dừng / Tiếp tục.
5. Kết quả gồm 4 bảng: Check textlink chi tiết, Đối chiếu kế hoạch, Link báo cần xóa, Textlink cần bù. Bảng nào cũng có nút sao chép để dán vào Google Sheets.
6. Bài lỗi 5xx / không kết nối được nằm ở mục KIỂM TRA LẠI và được tick sẵn: bấm **Kiểm tra lại** để chạy lại riêng các bài đó.
7. **Chỉnh tay trước khi gửi đối tác**: ở cột **Đề xuất** của bảng "Check textlink chi tiết", mỗi link có ô chọn *Đổi đề xuất…* → GIỮ hoặc XÓA LINK. Link chỉnh tay được gắn nhãn "chỉnh tay", ghi kèm đề xuất gốc của công cụ, và có ô ghi lý do (lý do này hiện ở cột Lý do trong danh sách "Link báo cần xóa" gửi đối tác). Danh sách cần xóa, số link cần bù và bảng đối chiếu kế hoạch tính lại ngay, không phải tải lại bài báo. Chọn *Theo công cụ* để bỏ chỉnh tay. Bộ lọc "Chỉnh tay" liệt kê các link đã sửa; khi kiểm tra lại, quyết định chỉnh tay vẫn được giữ.
8. **Tải báo cáo Excel** (đủ các sheet) hoặc **Tải file Excel gửi đối tác** (2 danh sách: link cần xóa, textlink cần bù).

Công cụ luôn mở thử từng link đích trong kế hoạch. Link trỏ tới URL đích đang lỗi hoặc chuyển hướng (301/302) được đề xuất **XÓA LINK**, và phần bù sẽ dùng URL mới mà link đích đang chuyển tới.

## Cấu hình

- Bộ từ khóa được nhớ theo từng domain trên máy: lần sau nhập lại domain là có sẵn.
- **Xuất cấu hình / Nhập cấu hình** (file .json) để cả nhóm dùng chung một bộ từ khóa, ngưỡng.
- Mục **Nâng cao**: số bài tải cùng lúc, thời gian chờ mỗi trang, thời gian chờ khi tải lại bài chưa thấy link, danh sách từ khóa độc hại.

## Chia sẻ kết quả cho đồng nghiệp

Dữ liệu lưu trong trình duyệt của từng máy. Muốn người khác xem: bấm **Xuất lượt này** (file .json) rồi gửi file; người nhận bấm nút **Các lượt kiểm tra** trên thanh trên cùng, chọn **Mở lượt kiểm tra từ file…**.

## Cập nhật phiên bản mới

Giải nén bản mới đè lên thư mục cũ, vào `chrome://extensions` bấm nút tải lại (↻) ở thẻ tiện ích. Các lượt kiểm tra đã lưu vẫn còn.

## Phát hành cho cả tổ chức (dành cho quản trị Google Workspace)

Thay vì mỗi người tự "Load unpacked", có thể đưa lên Chrome Web Store ở chế độ **Riêng tư** (chỉ người trong tổ chức thấy):

1. Đăng ký tài khoản nhà phát triển Chrome Web Store bằng tài khoản Workspace của tổ chức (phí một lần 5 USD).
2. Developer Dashboard → New item → tải file zip lên.
3. Mục Distribution chọn **Private** → "Everyone at <tên miền tổ chức>".
4. Điền mô tả, ảnh chụp màn hình, chính sách quyền riêng tư (công cụ không thu thập dữ liệu người dùng), giải thích quyền `<all_urls>` (cần để tải bài báo và trang đích bất kỳ) và `webRequest` (ghi mã chuyển hướng 301/302).
5. Sau khi được duyệt, quản trị viên có thể ép cài cho mọi người tại Admin console → Thiết bị → Chrome → Ứng dụng và tiện ích.

## Giới hạn cần biết

- Tab công cụ phải mở trong lúc chạy; đóng tab thì lượt chạy tạm dừng, mở lại bấm Tiếp tục.
- Một số báo chặn truy cập tự động (Cloudflare…): công cụ đánh dấu KIỂM TRA LẠI, cần mở tay để xác nhận.
- Kiểm tra index dựa trên robots.txt, thẻ meta robots và canonical của bài; không truy vấn Google.
