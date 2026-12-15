# Vận hành trang "Kiểm tra textlink báo"

Trang web (web/index.html) chỉ nhận dữ liệu và hiển thị kết quả. Trình duyệt không được phép mở các trang báo,
nên việc tải bài và chấm điểm do `worker.py` chạy trong một phiên Claude có quyền truy cập mạng.

## Luồng dữ liệu (kho dữ liệu của trang)

| Đường dẫn | Ai ghi | Nội dung |
|---|---|---|
| `jobs/<id>` | trang (khi gửi), worker (khi xong) | tên, trạng thái queued/running/done/error, cấu hình, tóm tắt, kết luận |
| `jobs/<id>/input/plan-NNN`, `deployed-NNN` | trang | `{kind, idx, rows}`, tối đa 150 dòng mỗi document |
| `jobs/<id>/results/cNNN` | worker | `{idx, checks:[...]}`, 40 link mỗi document |
| `jobs/<id>/results/meta` | worker | planStats, requests (bảng yêu cầu đối tác), targetDomain |
| `jobs/<id>/files/xNN` | worker | file Excel dạng base64, chia nhỏ |

## Claude chạy một lượt

1. Đọc `jobs/<id>` và `jobs/<id>/input` (db_list, lưu ra file), rồi đặt `status: "running"`.
2. `python3 worker.py assemble --docs <các file> --out job.json`
3. `python3 worker.py domains --job job.json`: liệt kê các đầu báo cần truy cập mạng.
4. `python3 worker.py run --job job.json --job-id <id> --out out/<id>`
5. Ghi lại các file theo `out/<id>/manifest.json` (db_write_files): kết quả trước, document `jobs/<id>` sau cùng.
