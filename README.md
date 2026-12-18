# Công cụ rà soát textlink báo so với kế hoạch

Đọc **file kế hoạch** và **danh sách link đối tác gửi**, tự mở từng bài báo để kiểm tra rồi xuất
báo cáo Excel + bản nháp nội dung gửi đối tác (gỡ / bù / sửa / bỏ bớt).

> **Dùng cho cả tổ chức:** bản tiện ích Chrome nằm trong thư mục [`extension/`](extension/), gói cài sẵn ở
> [`dist/kiem-tra-textlink-bao-v1.1.1.zip`](dist/kiem-tra-textlink-bao-v1.1.1.zip). Cách cài và dùng:
> [`extension/HUONG-DAN-CAI-DAT.md`](extension/HUONG-DAN-CAI-DAT.md). Tiện ích chạy ngay trong trình duyệt,
> không cần Python, cho kết quả trùng với bản Python (đối chiếu 453/453 link báo).

## 1. Cài đặt (một lần)

Cần Python 3.10 trở lên.

```bash
pip install -r requirements.txt
```

Chạy thử với dữ liệu giả lập (không cần mạng) để xem mẫu báo cáo:

```bash
python run_check.py --demo
```

## 2. Chuẩn bị 2 file đầu vào

Xuất từ Google Sheets ra `.xlsx` hoặc `.csv`. Không cần sửa tên cột, công cụ tự dò dòng tiêu đề.

| File | Cột cần có | Cột tùy chọn |
|---|---|---|
| Kế hoạch | `URL đích`, `Từ khóa` | `Mô tả trước`, `Mô tả sau`, `Dofollow`, `Số link`, `STT` |
| Đối tác gửi | `LINK` | `QUẢNG CÁO` (anchor đã đi), `URL đích`, `###` |

File mẫu nằm trong `samples/`.

## 3. Chạy

```bash
python run_check.py --plan ke-hoach.xlsx --deployed doi-tac-bao-cao.xlsx
```

Trên Windows có thể bấm đúp `chay-kiem-tra.bat` rồi kéo-thả 2 file vào cửa sổ.

Kết quả nằm trong thư mục `ket-qua/`:

- `bao-cao-textlink-<ngày giờ>.xlsx` – báo cáo chi tiết
- `yeu-cau-doi-tac-<ngày giờ>.md` – nội dung gửi đối tác, dán được vào email/Zalo

Tùy chọn hay dùng:

| Tùy chọn | Tác dụng |
|---|---|
| `--limit 20` | Chỉ kiểm tra 20 dòng đầu để chạy thử |
| `--render` | Mở bằng trình duyệt ẩn những trang không thấy link trong HTML gốc (link chèn bằng JavaScript). Cần `pip install playwright` và `playwright install chromium` |
| `--index serper` | Kiểm tra index Google qua API serper.dev (đặt biến môi trường `SERPER_API_KEY`) |
| `--index google_cse` | Kiểm tra index qua Google Custom Search (`GOOGLE_CSE_KEY`, `GOOGLE_CSE_CX`) |
| `--index-file index.csv` | Nạp kết quả index bạn tự kiểm tra (cột link + cột `có`/`không`) |
| `--no-scope` | Bỏ bước dò phạm vi lặp, chạy nhanh hơn |
| `--no-dest` | Bỏ bước bấm thử link đích |
| `--out thu-muc` | Đổi thư mục xuất báo cáo |

## 4. Công cụ kiểm tra theo 3 bước

**Bước 1 – Mã HTTP của bài báo**

| Mã | Xử lý |
|---|---|
| 4xx (kể cả soft 404, redirect lòng vòng) | Dừng, đề xuất **XÓA LINK**, các cột sau để trống |
| 5xx / không kết nối được | Dừng, đề xuất **KIỂM TRA LẠI**, các cột sau để trống |
| 301 sang bài khác | Ghi link báo mới vào cột "Link báo mới", rồi kiểm tra chi tiết như 200 |
| 200 | Kiểm tra chi tiết |

**Bước 2 – Có link về domain kiểm tra không?** Tìm mọi thẻ `<a>` trỏ về domain đã nhập (không chỉ link đối tác báo). Không có thì **XÓA LINK** (không tính vào số link đã đi).

**Bước 3 – Kiểm tra chi tiết**: vị trí đặt link (Sidebar / Khối chuyên mục, tin liên quan / Khối quảng cáo, textlink / Footer / Trong nội dung bài / Ngoài bài), anchor thực tế kèm mô tả trước – sau, anchor gắn link, URL đích, đúng kế hoạch hay không (anchor, URL đích, ngữ cảnh phải khớp 100%), trạng thái link đích (nếu bật "Bấm thử từng link đích"), rel, nhận định chủ đề (Khớp chủ đề / Không liên quan), vấn đề phát hiện.

## 5. Quy tắc ra đề xuất

Đối tác không sửa được gói textlink đã đặt (không đổi anchor hay URL đích trên cùng một ID), nên chỉ có ba hướng:
link đạt thì **giữ**, link chưa đạt thì **xóa**, anchor còn thiếu thì **bù** bằng gói mới.

| Đề xuất | Khi nào |
|---|---|
| GIỮ | Link đạt |
| XÓA LINK | Sai anchor, sai ngữ cảnh, URL đích sai, đi qua trang trung gian, link đích không trả 200, không liên quan chủ đề, link ẩn, nofollow, noindex, ngoài kế hoạch; anchor dư **hơn 3** link (xóa link chất lượng thấp nhất); bài lỗi 4xx hoặc không có link về domain kiểm tra (không tính vào số link đã đi). Cột Lý do ghi rõ từng trường hợp |
| KIỂM TRA LẠI | Bài lỗi 5xx hoặc không kết nối được: tick chọn và bấm "Kiểm tra lại" trên trang |
| BỎ DÒNG TRÙNG | Đối tác báo cùng một bài hai lần |

Số cần bù của mỗi anchor = Kế hoạch − số link giữ − số bài đang chờ kiểm tra lại. Dư từ 1 đến 3 link được chấp nhận
(đổi ở ô "Số link dư được chấp nhận" hoặc `over_tolerance`).

**Gửi đối tác hai danh sách riêng** (một file Excel, hai sheet):

1. **Link báo cần xóa**: STT, Link báo, Anchor, URL đích, Lý do.
2. **Textlink cần bù**: cùng định dạng file kế hoạch (STT, Mô tả trước, Từ khóa, Mô tả sau, Dofollow, URL đích, Số link) và cột Ghi chú. Nếu URL đích kế hoạch đang chuyển hướng, dòng bù dùng URL mới; nếu URL đó lỗi, Ghi chú nhắc chọn URL khác.

**Kiểm tra lại**: trên trang, tick các link báo cần kiểm tra lại (các bài KIỂM TRA LẠI được tick sẵn) rồi bấm "Kiểm tra lại".
Claude chỉ tải lại các bài đó, các bài khác giữ kết quả cũ, rồi cập nhật hai danh sách.

Trên trang, tab **Check textlink chi tiết** có nút "Sao chép bảng" (chép các dòng đang lọc, dán thẳng vào Excel / Google Sheets).

**Báo cáo Excel đầy đủ**: Tổng quan, Check textlink chi tiết (16 cột), Đối chiếu kế hoạch (Kế hoạch, Thực tế, Hợp lệ, Xóa, Thiếu, Dư, Kết luận) và hai sheet gửi đối tác: Link báo cần xóa, Textlink cần bù.

## 6. Chỉnh `config.yaml` cho từng chiến dịch

- `target_domain`: site đích.
- `topic`: từ khóa lõi, từ khóa ngành (trên giao diện web hai ô này tự điền theo domain), từ khóa chủ đề cấm (mặc định) và ngưỡng điểm.
- `media_tiers`: phân hạng đầu báo mặc định, chỉ dùng nội bộ để chọn link giữ lại khi phải gỡ bớt link dư.
- `rules`: ngưỡng khớp anchor, ngưỡng dư, số link ra ngoài tối đa…
- `http`: số luồng, thời gian chờ, khoảng nghỉ giữa các lần tải cùng một site.

## 7. Giới hạn cần biết

- **Index**: không có API hay file nhập tay thì công cụ chỉ biết trang *bị chặn* index, không khẳng định được *đã index*. Báo cáo để sẵn link `site:` ở cột "Bấm để kiểm tra index".
- **Phạm vi lặp** là ước lượng từ vài trang mẫu, không đếm chính xác số trang.
- **Chủ đề** chấm theo từ khóa. Bài có điểm sát ngưỡng nên xem lại bằng mắt.
- Một số báo chặn truy cập tự động. Các bài đó được đánh dấu KIỂM TRA LẠI chứ không bị kết luận là link chết.

## 8. Kiểm thử

```bash
python -m pytest tests -q
```
