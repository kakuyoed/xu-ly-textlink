# -*- coding: utf-8 -*-
"""Du lieu DEMO: mot 'internet gia lap' de chay thu cong cu khi chua co file that
(va de kiem thu tu dong). Moi tinh huong loi thuong gap deu co mat."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import xlsxwriter

from .config import Config
from .fetcher import Fetcher, FetchResult

T = "https://techsouth.vn"

PLAN = [
    # stt, mo ta truoc, tu khoa, mo ta sau, dofollow, url dich, so link
    (1, "", "Công ty điện mặt trời", "Tech South", 1, f"{T}/", 2),
    (2, "Bảng giá", "Lắp điện năng lượng mặt trời", "", 1, f"{T}/bang-chi-phi-lap-dien-nang-luong-mat-troi/", 2),
    (3, "Chi phí", "Lắp điện mặt trời", "tại Tech South", 1, f"{T}/bang-chi-phi-lap-dien-nang-luong-mat-troi/", 2),
    (4, "Giải pháp", "Điện năng lượng mặt trời gia đình", "", 1, f"{T}/dien-nang-luong-mat-troi-gia-dinh/", 2),
    (5, "Dịch vụ năng lượng", "ESCO", "là gì", 1, f"{T}/esco-la-gi/", 2),
    (6, "", "Kinh nghiệm mua đèn năng lượng mặt trời", "", 1, f"{T}/kinh-nghiem-mua-den-nang-luong-mat-troi/", 2),
    (7, "", "Đèn năng lượng mặt trời loại nào tốt", "", 1, f"{T}/den-nang-luong-mat-troi-loai-nao-tot/", 1),
    (8, "Lắp hệ thống", "Điện mặt trời Vũng Tàu", "Tech South", 1, f"{T}/giai-phap-dien-nang-luong-mat-troi-tai-vung-tau/", 2),
]

# --------------------------------------------------------------------------- #
ENERGY = [
    "Tập đoàn đã ký kết hợp tác phát triển điện gió ngoài khơi với các đối tác nhằm thúc đẩy năng lượng tái tạo tại Việt Nam trong giai đoạn tới.",
    "Theo quy hoạch điện VIII, công suất điện gió và điện mặt trời sẽ tăng mạnh, góp phần giảm phát thải và hướng tới net zero vào năm 2050.",
    "Các chuyên gia cho rằng năng lượng xanh cần đi kèm hạ tầng lưu trữ năng lượng và cơ chế giá điện phù hợp để thu hút nhà đầu tư.",
    "Nhiều doanh nghiệp đã chủ động lắp điện mặt trời áp mái để tiết kiệm điện và giảm hóa đơn tiền điện hằng tháng.",
]
MISS = [
    "Đêm chung kết cuộc thi sắc đẹp diễn ra tại nhà hát lớn với sự tham gia của hơn bốn mươi thí sinh đến từ nhiều tỉnh thành trên cả nước.",
    "Ban giám khảo đánh giá cao phần thi ứng xử của các thí sinh, đặc biệt là những câu trả lời về văn hóa và giáo dục.",
    "Tân hoa hậu chia sẻ cô sẽ dành thời gian cho các hoạt động thiện nguyện trong nhiệm kỳ của mình.",
]
CASINO = [
    "Soi kèo nhà cái hôm nay cho trận cầu tâm điểm, tỷ lệ cá cược được cập nhật liên tục từ các nhà cái uy tín.",
    "Người chơi có thể tham gia casino trực tuyến, nổ hũ và game bài đổi thưởng với nhiều khuyến mãi hấp dẫn.",
    "Hướng dẫn đăng ký tài khoản nhà cái và nhận thưởng cá cược lần đầu nhanh chóng.",
]


def _a(href: str, text: str, rel: str = "", extra: str = "") -> str:
    r = f' rel="{rel}"' if rel else ""
    return f'<a href="{href}"{r}{extra}>{text}</a>'


def _page(title: str, category: str, paras: list[str], *, sidebar: str = "", footer: str = "",
          head: str = "", samples: list[str] | None = None, cat_url: str = "/kinh-te") -> bytes:
    body = "\n".join(f"<p>{p}</p>" for p in paras)
    more = "\n".join(f'<li><a href="{s}">Tin liên quan</a></li>' for s in (samples or []))
    html = f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<title>{title}</title><meta name="description" content="{title}">{head}</head><body>
<header><nav class="main-menu"><a href="/">Trang chủ</a><a href="{cat_url}">{category}</a></nav></header>
<ul class="breadcrumb"><li><a href="/">Trang chủ</a></li><li><a href="{cat_url}">{category}</a></li></ul>
<div class="container"><div class="detail-content"><h1>{title}</h1>
{body}
</div>
<div class="col-right"><div class="box-tin-moi"><ul>{more}</ul></div>{sidebar}</div></div>
<footer class="site-footer"><p>Cơ quan chủ quản – Giấy phép hoạt động báo điện tử</p>{footer}</footer>
</body></html>"""
    return html.encode("utf-8")


def _textlink_box(*links: str, filler: int = 0) -> str:
    items = [f"<li>{l}</li>" for l in links]
    items += [f'<li><a href="https://doitac{i}.vn/dich-vu">Dịch vụ đối tác {i}</a></li>' for i in range(filler)]
    return '<div class="box-textlink"><ul>' + "".join(items) + "</ul></div>"


def build_web() -> tuple[dict[str, tuple[int, bytes, str]], list[tuple[str, str]], dict[str, bool]]:
    """Tra ve (web, danh sach doi tac bao, ket qua index nhap tay).
    web[url] = (ma_http, noi_dung, chuyen_huong_toi)"""
    web: dict[str, tuple[int, bytes, str]] = {}
    rows: list[tuple[str, str]] = []
    idx: dict[str, bool] = {}

    def add(url: str, anchor: str, content: bytes | None, *, status: int = 200, to: str = "",
            indexed: bool | None = True) -> None:
        web[url] = (status, content or b"", to)
        rows.append((url, anchor))
        if indexed is not None:
            idx[url] = indexed

    kn = _a(f"{T}/kinh-nghiem-mua-den-nang-luong-mat-troi/", "Kinh nghiệm mua đèn năng lượng mặt trời")
    den = _a(f"{T}/den-nang-luong-mat-troi-loai-nao-tot/", "Đèn năng lượng mặt trời loại nào tốt ?")

    # ---- P6: 6 link cho dong ke hoach chi can 2  -> du 4, phai bo bot
    add("https://1thegioi.vn/petrovietnam-tien-phong-cung-cac-doi-tac-dan-mach-phat-trien-dien-gio-ngoai-khoi-260221.html",
        "Kinh nghiệm mua đèn năng lượng mặt trời",
        _page("PetroVietnam tiên phong cùng các đối tác Đan Mạch phát triển điện gió ngoài khơi", "Kinh tế",
              ENERGY, sidebar=_textlink_box(kn), samples=["/kinh-te/tin-nang-luong-khac-260300.html"]))
    add("https://sohuutritue.net.vn/cong-ty-tnhh-dien-mat-troi-solar-th-nhan-top-10-san-pham-dich-vu-vang-d346917.html",
        "Kinh nghiệm mua đèn năng lượng mặt trời",
        _page("Công ty TNHH điện mặt trời Solar TH nhận Top 10 sản phẩm dịch vụ vàng", "Doanh nghiệp",
              ENERGY[2:] + ENERGY[:1], sidebar=_textlink_box(kn, filler=9),
              samples=["/doanh-nghiep/bai-viet-khac-d346000.html"]))
    add("https://doanhnghiepkinhtexanh.vn/khoi-cong-du-an-nha-may-dien-gio-quang-ninh-1-tai-phuong-hoanh-bo-a47299.html",
        "Kinh nghiệm mua đèn năng lượng mặt trời",
        _page("Khởi công dự án nhà máy điện gió Quảng Ninh 1", "Kinh tế xanh", ENERGY[:3],
              sidebar=_textlink_box(kn, filler=3), samples=["/kinh-te-xanh/bai-khac-a47000.html"]))
    add("https://baocantho.com.vn/han-quoc-lay-loi-nhuan-tu-dien-mat-troi-lo-phuc-loi-xa-hoi-a202287.html",
        "Kinh nghiệm mua đèn năng lượng mặt trời",
        _page("Hàn Quốc lấy lợi nhuận từ điện mặt trời lo phúc lợi xã hội", "Quốc tế", ENERGY,
              sidebar=_textlink_box(kn), samples=["/quoc-te/tin-khac-a202000.html"]))
    add("https://kinhtemoitruong.vn/dien-mat-troi-trong-cuoc-dua-tu-dat-sang-mat-nuoc-116228.html",
        "Kinh nghiệm mua đèn năng lượng mặt trời",
        _page("Điện mặt trời trong cuộc đua từ đất sang mặt nước", "Năng lượng",
              ENERGY + [f"Người dùng nên tham khảo {kn} trước khi chọn sản phẩm cho gia đình."]))
    add("https://tintuctonghop24h.vn/hoa-hau-dang-quang-dem-chung-ket-98123.html",
        "Kinh nghiệm mua đèn năng lượng mặt trời",
        _page("Hoa hậu đăng quang trong đêm chung kết", "Giải trí", MISS,
              footer=_textlink_box(kn, filler=14), cat_url="/giai-tri"))

    add("https://tinnhanhdoanhnghiep.vn/doanh-nghiep-chuyen-doi-xanh-de-giu-don-hang-xuat-khau-77120.html",
        "Kinh nghiệm mua đèn năng lượng mặt trời",
        _page("Doanh nghiệp chuyển đổi xanh để giữ đơn hàng xuất khẩu", "Doanh nghiệp",
              ["Nhiều doanh nghiệp dệt may đang chuyển đổi xanh để đáp ứng yêu cầu của đối tác nhập khẩu.",
               "Việc đầu tư dây chuyền mới giúp giảm chi phí vận hành và nâng cao năng suất lao động.",
               "Hiệp hội khuyến nghị doanh nghiệp xây dựng lộ trình rõ ràng cho giai đoạn tới."],
              sidebar=_textlink_box(kn, filler=7)))

    # ---- P7: 3 link cho dong chi can 1 -> du 2, chap nhan
    for u, t in [
        ("https://doanhnghiephoinhap.vn/bao-gia-nhom-tu-trung-dong-don-giang-manh-vao-tham-vong-dien-mat-troi-my-137897.html",
         "Giá nhôm từ Trung Đông giáng mạnh vào tham vọng điện mặt trời Mỹ"),
        ("https://baovanhoa.vn/dien-mat-troi-but-toc-mo-ra-ky-nguyen-tang-truong-xanh-221108.html",
         "Điện mặt trời bứt tốc mở ra kỷ nguyên tăng trưởng xanh"),
        ("https://thuonghieucongluan.com.vn/gia-lai-chap-thuan-loat-du-an-dien-gio-dien-mat-troi-a314204.html",
         "Gia Lai chấp thuận loạt dự án điện gió, điện mặt trời gần 5.000 tỷ đồng"),
    ]:
        add(u, "Đèn năng lượng mặt trời loại nào tốt ?",
            _page(t, "Kinh tế", ENERGY, sidebar=_textlink_box(den)))

    # ---- P1: 1 dat chuan trong bai + 1 bai 404 -> thieu 1
    add("https://nangluongvietnam.vn/xu-huong-dien-mat-troi-ap-mai-cho-doanh-nghiep-31001.html",
        "Công ty điện mặt trời",
        _page("Xu hướng điện mặt trời áp mái cho doanh nghiệp", "Năng lượng tái tạo",
              ENERGY + ["Doanh nghiệp nên chọn " + _a(f"{T}/", "Công ty điện mặt trời") +
                        " Tech South để được khảo sát và tư vấn miễn phí."]))
    add("https://baodansinh.vn/bai-viet-da-bi-go-55120.html", "Công ty điện mặt trời", None, status=404,
        indexed=None)

    # ---- P2: 1 dat + 1 sai anchor
    add("https://congthuong.vn/bang-gia-lap-dien-nang-luong-mat-troi-moi-nhat-40112.html",
        "Lắp điện năng lượng mặt trời",
        _page("Thị trường điện mặt trời áp mái sôi động trở lại", "Năng lượng",
              ENERGY + ["Tham khảo Bảng giá " + _a(f"{T}/bang-chi-phi-lap-dien-nang-luong-mat-troi/",
                                                    "Lắp điện năng lượng mặt trời") + " mới nhất năm nay."]))
    add("https://petrotimes.vn/nhu-cau-lap-dien-mat-troi-tang-cao-mua-nang-nong-71230.html",
        "Lắp điện năng lượng mặt trời",
        _page("Nhu cầu lắp điện mặt trời tăng cao mùa nắng nóng", "Năng lượng xanh",
              ENERGY + ["Xem thêm " + _a(f"{T}/bang-chi-phi-lap-dien-nang-luong-mat-troi/",
                                         "tại đây") + " để biết chi tiết."]))

    # ---- P3: 1 nofollow + 1 bai khong co link
    add("https://vietnamfinance.vn/chi-phi-lap-dien-mat-troi-cho-ho-gia-dinh-20180504.html",
        "Lắp điện mặt trời",
        _page("Chi phí đầu tư điện mặt trời hộ gia đình giảm mạnh", "Tài chính",
              ENERGY + ["Chi phí " + _a(f"{T}/bang-chi-phi-lap-dien-nang-luong-mat-troi/",
                                        "Lắp điện mặt trời", rel="nofollow noopener") +
                        " tại Tech South hiện ở mức hợp lý."]))
    add("https://markettimes.vn/thi-truong-dien-mat-troi-ap-mai-quy-4-88341.html", "Lắp điện mặt trời",
        _page("Thị trường điện mặt trời áp mái quý 4", "Thị trường", ENERGY))

    # ---- P4: 1 dat + 1 chu de doc hai + 1 noindex
    gd = _a(f"{T}/dien-nang-luong-mat-troi-gia-dinh/", "Điện năng lượng mặt trời gia đình")
    add("https://moitruongvadothi.vn/giai-phap-dien-nang-luong-mat-troi-gia-dinh-tiet-kiem-a9912.html",
        "Điện năng lượng mặt trời gia đình",
        _page("Hộ gia đình tiết kiệm điện nhờ điện mặt trời áp mái", "Môi trường",
              ENERGY + [f"Giải pháp {gd} đang được nhiều hộ dân lựa chọn."]))
    add("https://keobong88.vn/soi-keo-nha-cai-hom-nay-30021.html", "Điện năng lượng mặt trời gia đình",
        _page("Soi kèo nhà cái hôm nay – tỷ lệ cá cược mới nhất", "Thể thao", CASINO,
              footer=_textlink_box(gd, filler=20), cat_url="/the-thao"), indexed=None)
    add("https://diendandoanhnghiep.vn/tag/dien-mat-troi-gia-dinh-778.html", "Điện năng lượng mặt trời gia đình",
        _page("Điện mặt trời gia đình – tin tức mới nhất", "Chủ đề",
              ENERGY + [f"Giải pháp {gd} cho hộ dân."],
              head='<meta name="robots" content="noindex,follow">'), indexed=None)

    # ---- P5: 1 dat + 1 sai URL dich
    add("https://nhipcaudautu.vn/mo-hinh-esco-giup-doanh-nghiep-giam-chi-phi-nang-luong-3340021.html", "ESCO",
        _page("Mô hình ESCO giúp doanh nghiệp giảm chi phí năng lượng", "Doanh nghiệp",
              ENERGY + ["Dịch vụ năng lượng " + _a(f"{T}/esco-la-gi/", "ESCO") +
                        " là gì và vì sao được quan tâm?"]))
    add("https://theleader.vn/esco-va-xu-huong-dau-tu-dien-mat-troi-khong-von-d40021.html", "ESCO",
        _page("ESCO và xu hướng đầu tư điện mặt trời không vốn", "Đầu tư",
              ENERGY + ["Dịch vụ năng lượng " + _a(f"{T}/", "ESCO") + " là gì?"]))

    # ---- P8: redirect ve trang chu + link an + sai chu de  -> thieu 2
    vt = _a(f"{T}/giai-phap-dien-nang-luong-mat-troi-tai-vung-tau/", "Điện mặt trời Vũng Tàu")
    add("https://vietnambiz.vn/dien-mat-troi-vung-tau-bai-cu-2019.html", "Điện mặt trời Vũng Tàu", None,
        status=301, to="https://vietnambiz.vn/", indexed=None)
    add("https://tapchicongthuong.vn/ba-ria-vung-tau-phat-trien-nang-luong-sach-11872.html",
        "Điện mặt trời Vũng Tàu",
        _page("Bà Rịa – Vũng Tàu phát triển năng lượng sạch", "Công nghiệp",
              ENERGY + [f'<span style="display:none">Lắp hệ thống {vt} Tech South</span>']))
    add("https://tintuctonghop24h.vn/ket-qua-cuoc-thi-sac-dep-98200.html", "Điện mặt trời Vũng Tàu",
        _page("Kết quả cuộc thi sắc đẹp toàn quốc", "Giải trí",
              MISS + [f"Lắp hệ thống {vt} Tech South."], cat_url="/giai-tri"), indexed=False)

    # ---- bai doi URL (301 sang slug moi) nhung link van con -> chi luu y, khong go
    web["https://nangluongvietnam.vn/esco-mo-hinh-moi-cho-dien-mat-troi-31555.html"] = (
        200, _page("ESCO – mô hình mới cho điện mặt trời doanh nghiệp", "Năng lượng tái tạo",
                   ENERGY + ["Dịch vụ năng lượng " + _a(f"{T}/esco-la-gi/", "ESCO") + " là gì?"]), "")
    add("https://nangluongvietnam.vn/esco-mo-hinh-moi-31555.html", "ESCO", None, status=301,
        to="https://nangluongvietnam.vn/esco-mo-hinh-moi-cho-dien-mat-troi-31555.html")

    # ---- cac tinh huong khac
    add("https://baodautu.vn/thiet-bi-gia-dung-tiet-kiem-dien-d21990.html", "Máy lọc nước Tech South",
        _page("Thiết bị gia dụng tiết kiệm điện lên ngôi", "Tiêu dùng",
              ENERGY[2:] + ["Tham khảo " + _a(f"{T}/may-loc-nuoc/", "Máy lọc nước Tech South") + " tại đây."]))
    add("https://cafef.vn/dien-mat-troi-ap-mai-188240101.chn", "Đèn năng lượng mặt trời loại nào tốt ?", b"Forbidden",
        status=403, indexed=None)
    add("https://vneconomy.vn/dau-tu-dien-mat-troi-ap-mai-cho-nha-xuong.htm", "Lắp điện năng lượng mặt trời",
        _page("Đầu tư điện mặt trời áp mái cho nhà xưởng", "Đầu tư", ENERGY,
              sidebar='<div id="ads-zone"></div><script>var ads=[{"u":"https://techsouth.vn/bang-chi-phi-'
                      'lap-dien-nang-luong-mat-troi/","t":"Lắp điện năng lượng mặt trời"}];</script>'),
        indexed=None)
    # dong trung lap (cung bai, cung anchor voi dong dau tien)
    rows.append((rows[0][0], rows[0][1]))

    # ---- trang phu: trang chu, chuyen muc, bai khac  (de do pham vi lap)
    sitewide = {"sohuutritue.net.vn": kn, "tintuctonghop24h.vn": kn, "keobong88.vn": gd}
    for url in list(web):
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        box = sitewide.get(parts.netloc, "")
        home = _page("Trang chủ", "Tin mới", ENERGY[:2], sidebar=_textlink_box(box) if box else "",
                     footer=_textlink_box(box) if box else "")
        web.setdefault(base + "/", (200, home, ""))
        web.setdefault(base + "/robots.txt", (200, b"User-agent: *\nAllow: /\n", ""))
        for path in ("/kinh-te", "/giai-tri", "/the-thao", "/doanh-nghiep/bai-viet-khac-d346000.html",
                     "/kinh-te/tin-nang-luong-khac-260300.html", "/kinh-te-xanh/bai-khac-a47000.html",
                     "/quoc-te/tin-khac-a202000.html"):
            web.setdefault(base + path, (200, _page("Tin khác", "Tin mới", ENERGY[:2],
                                                    sidebar=_textlink_box(box) if box else "",
                                                    footer=_textlink_box(box) if box else ""), ""))

    # ---- website dich
    ok = _page("Tech South – Điện mặt trời", "Giải pháp", ENERGY)
    for p in PLAN:
        web[p[5]] = (200, ok, "")
    web[f"{T}/may-loc-nuoc/"] = (404, b"", "")
    web[f"{T}/robots.txt"] = (200, b"User-agent: *\nAllow: /\n", "")
    return web, rows, idx


class DemoFetcher(Fetcher):
    """Fetcher doc tu 'internet gia lap' thay vi goi mang that."""

    def __init__(self, cfg: Config, web: dict[str, tuple[int, bytes, str]]):
        super().__init__(cfg)
        self.web = web

    def _get(self, url: str) -> FetchResult:
        chain: list[tuple[int, str]] = []
        cur = url
        for _ in range(6):
            status, content, to = self.web.get(cur, (404, b"", ""))
            chain.append((status, cur))
            if status in (301, 302, 307, 308) and to:
                cur = to
                continue
            return FetchResult(url=url, final_url=cur, status=status, chain=chain, content=content,
                               content_type="text/html; charset=utf-8")
        return FetchResult(url=url, status=0, error="Redirect lòng vòng (quá nhiều lần chuyển hướng)")


def write_sample_inputs(folder: str | Path) -> tuple[Path, Path, Path]:
    """Ghi 3 file mau: ke hoach, danh sach doi tac, ket qua index nhap tay."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    web, rows, idx = build_web()

    plan_path = folder / "ke-hoach-mau.xlsx"
    wb = xlsxwriter.Workbook(str(plan_path))
    ws = wb.add_worksheet("Kế hoạch")
    h = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#990000", "align": "center"})
    total = sum(p[6] for p in PLAN)
    for i, name in enumerate(["STT", "Mô tả trước", "Từ khóa", "Mô tả sau", "Dofollow", "URL đích",
                              f"Số link: {total}"]):
        ws.write(0, i, name, h)
    for r, p in enumerate(PLAN, start=1):
        for cidx, v in enumerate(p):
            ws.write(r, cidx, v)
    ws.set_column(1, 3, 34)
    ws.set_column(5, 5, 70)
    wb.close()

    dep_path = folder / "doi-tac-bao-cao-mau.xlsx"
    wb = xlsxwriter.Workbook(str(dep_path), {"strings_to_urls": False})
    ws = wb.add_worksheet("Danh sách")
    h = wb.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#1B4F9C", "align": "center"})
    for i, name in enumerate(["###", "LINK", "QUẢNG CÁO"]):
        ws.write(0, i, name, h)
    for r, (u, a) in enumerate(rows, start=1):
        ws.write(r, 0, r)
        ws.write_string(r, 1, u)
        ws.write_string(r, 2, a)
    ws.set_column(1, 1, 110)
    ws.set_column(2, 2, 44)
    wb.close()

    idx_path = folder / "index-nhap-tay-mau.csv"
    lines = ["link,index"] + [f"{u},{'co' if v else 'khong'}" for u, v in idx.items()]
    idx_path.write_text("\n".join(lines), encoding="utf-8")
    return plan_path, dep_path, idx_path
