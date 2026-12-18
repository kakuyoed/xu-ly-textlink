# Vận hành trang "Kiểm tra textlink báo"

Trang web (web/index.html) chỉ nhận dữ liệu và hiển thị kết quả. Trình duyệt không được phép mở các trang báo,
nên việc tải bài và chấm điểm do `worker.py` chạy trong một phiên Claude có quyền truy cập mạng.

## Luồng dữ liệu (kho dữ liệu của trang)

| Đường dẫn | Ai ghi | Nội dung |
|---|---|---|
| `jobs/<id>` | trang (khi gửi, khi yêu cầu kiểm tra lại), worker (khi xong) | tên, trạng thái queued/running/done/error, cấu hình, tóm tắt, kết luận, `recheck` |
| `jobs/<id>/input/plan-NNN`, `deployed-NNN` | trang | `{kind, idx, rows}`, tối đa 150 dòng mỗi document |
| `jobs/<id>/results/cNNN` | worker | `{idx, checks:[...]}`, 40 link mỗi document |
| `jobs/<id>/results/meta` | worker | planStats, removals (danh sách 1: link báo cần xóa), topups (danh sách 2: textlink cần bù), targetDomain |
| `jobs/<id>/files/xNN` | worker | file Excel dạng base64, chia nhỏ |

## Claude chạy một lượt

1. Đọc `jobs/<id>` và `jobs/<id>/input` (db_list, lưu ra file), rồi đặt `status: "running"`.
2. `python3 worker.py assemble --docs <các file> --out job.json`
3. `python3 worker.py domains --job job.json`: liệt kê các đầu báo cần truy cập mạng.
4. `python3 worker.py run --job job.json --job-id <id> --out out/<id>`
5. Ghi lại các file theo `out/<id>/manifest.json` (db_write_files): kết quả trước, document `jobs/<id>` sau cùng.
6. Nếu số document kết quả ít hơn lần trước, xóa các `results/cNNN` / `files/xNN` thừa.

## Claude kiểm tra lại một số link

Trang ghi `recheck: {status: "queued", urls: [...]}` vào `jobs/<id>` rồi gọi Claude ("Kiểm tra lại N link báo của lượt …").

1. Đọc `jobs/<id>`, đặt `recheck.status: "running"`, lưu `recheck.urls` ra `urls.txt` (mỗi dòng một link).
2. `python3 worker.py run --job out/<id>/job.json --job-id <id> --out out/<id> --recheck urls.txt`
   Worker chỉ tải lại các link này; các link khác lấy từ `out/<id>/cache` của lần chạy trước
   (nếu phiên Claude mới không còn thư mục này thì worker tải lại toàn bộ).
3. Ghi lại theo `manifest.json` như khi chạy một lượt. `job-update.json` có sẵn `recheck.status: "done"`,
   số link vẫn lỗi và các link đổi đề xuất.
