# Công cụ rà soát textlink báo so với kế hoạch

Đọc **file kế hoạch** và **danh sách link đối tác gửi**, tự mở từng bài báo để kiểm tra rồi xuất
báo cáo Excel + bản nháp nội dung gửi đối tác (gỡ / bù / sửa / bỏ bớt).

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

## 4. Công cụ kiểm tra những gì

| Hạng mục | Cách kiểm tra |
|---|---|
| Mã HTTP | 200 / 404 / 5xx, chuỗi redirect, redirect lòng vòng, soft 404, bài bị đẩy về trang khác |
| Có link không | Tìm mọi thẻ `<a>` trỏ về site đích, kể cả link đi qua trang trung gian và link ẩn (`display:none`…) |
| Anchor | So với cột Từ khóa: khớp chính xác / lệch nhẹ / sai. Bỏ qua khác biệt hoa-thường, dấu câu, kiểu gõ dấu |
| URL đích | So với kế hoạch, rồi bấm thử link để xem có dẫn đúng trang và trả mã 200 không |
| Ngữ cảnh | Lấy đoạn chữ ngay trước và sau link, so với Mô tả trước / Mô tả sau |
| Vị trí | Trong câu văn / dòng riêng trong bài / khối trong bài / sidebar / footer / header / khối quảng cáo |
| Phạm vi lặp | Với link ngoài thân bài: tải thêm trang chủ, trang chuyên mục và vài bài khác cùng site xem link có lặp lại không |
| Chủ đề | Chấm 0–100 theo từ khóa chủ đề trong tiêu đề, mô tả, chuyên mục, thân bài; phát hiện chủ đề độc hại |
| Chất lượng bài | Số link dofollow ra ngoài trong thân bài, link có nằm trong khối bán textlink không |
| Index | noindex, `X-Robots-Tag`, robots.txt, canonical; tra Google nếu có API hoặc file nhập tay |
| Số lượng | Từng dòng kế hoạch: đủ / thiếu / dư, sau khi đã trừ link lỗi |

## 5. Quy tắc ra đề xuất

| Đề xuất | Khi nào |
|---|---|
| GIỮ | Link đạt |
| SỬA | Sai anchor, sai URL đích, nofollow trong khi kế hoạch dofollow, link qua trung gian |
| GỠ | Link lỗi nặng (404, không index, sai chủ đề, link ẩn…) và gỡ đi vẫn đủ số lượng |
| GỠ & BÙ | Link lỗi nặng và gỡ đi thì thiếu số lượng |
| GẮN LẠI / BÙ | Đối tác báo đã đi nhưng trên trang không có link |
| BỎ BỚT (dư) | Dòng kế hoạch dư **hơn 3** link: bỏ các link điểm chất lượng thấp nhất, giữ link tốt |
| XÁC NHẬN LẠI | Link có thật nhưng anchor/URL đích không nằm trong kế hoạch |
| KIỂM TRA TAY | Trang chặn công cụ (401/403) hoặc nghi link chèn bằng JavaScript |

Dư từ 1 đến 3 link trên một dòng kế hoạch được chấp nhận. Đổi ngưỡng ở `over_tolerance` trong `config.yaml`.

## 6. Chỉnh `config.yaml` cho từng chiến dịch

- `target_domain`: site đích.
- `topic`: từ khóa lõi, từ khóa ngành, từ khóa độc hại và hai ngưỡng điểm chủ đề.
- `media_tiers`: danh sách phân hạng đầu báo. **Danh sách có sẵn chỉ là gợi ý**, bạn nên sửa theo đánh giá của mình vì nó chiếm 30/100 điểm chất lượng.
- `rules`: ngưỡng khớp anchor, ngưỡng dư, số link ra ngoài tối đa…
- `http`: số luồng, thời gian chờ, khoảng nghỉ giữa các lần tải cùng một site.

## 7. Giới hạn cần biết

- **Index**: không có API hay file nhập tay thì công cụ chỉ biết trang *bị chặn* index, không khẳng định được *đã index*. Báo cáo để sẵn link `site:` ở cột "Bấm để kiểm tra index".
- **Phạm vi lặp** là ước lượng từ vài trang mẫu, không đếm chính xác số trang.
- **Uy tín đầu báo** lấy từ danh sách trong `config.yaml`, công cụ không tự đo.
- **Chủ đề** chấm theo từ khóa. Bài có điểm sát ngưỡng nên xem lại bằng mắt.
- Một số báo chặn truy cập tự động. Các bài đó được đánh dấu KIỂM TRA TAY chứ không bị kết luận là link chết.

## 8. Kiểm thử

```bash
python -m pytest tests -q
```
