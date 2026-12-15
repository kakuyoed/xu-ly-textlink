# -*- coding: utf-8 -*-
"""Do PHAM VI LAP cua textlink: link chi nam o 1 trang hay bi nhan ban ra nhieu trang / toan site.

Cach lam: voi moi link nam NGOAI than bai (sidebar/footer/khoi QC), tai them vai trang khac
cung domain (trang chu, trang chuyen muc, vai bai khac) roi xem link do co xuat hien khong.
Day la uoc luong tu mau nho, khong phai dem chinh xac so trang.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from urllib.parse import urlsplit

from .config import Config
from .extractor import FoundLink, PageInfo, PL_IN_BOX, parse_page
from .fetcher import Fetcher
from .textnorm import url_key

SC_SINGLE = "Chỉ trang này"
SC_INBODY = "Chỉ trang này (link trong thân bài)"
SC_MULTI = "Nhân bản nhiều trang"
SC_SITEWIDE = "Sitewide (toàn site)"
SC_SKIP = "Không kiểm tra"


@dataclass
class ScopeResult:
    label: str = SC_SKIP
    probed: int = 0
    found_on: int = 0
    detail: str = ""

    @property
    def replicated(self) -> bool:
        return self.label in (SC_MULTI, SC_SITEWIDE)


class ScopeProber:
    def __init__(self, cfg: Config, fetcher: Fetcher, enabled: bool = True):
        self.cfg = cfg
        self.fetcher = fetcher
        self.enabled = enabled
        self.n = int(cfg.rule("sitewide_probe_pages", 3))
        self._pages: dict[str, tuple[set[str], list[str]] | None] = {}
        self._lock = threading.Lock()

    def _page(self, url: str) -> tuple[set[str], list[str]] | None:
        """(tap URL dich xuat hien tren trang, mau link bai viet noi bo); None neu khong tai duoc."""
        with self._lock:
            if url in self._pages:
                return self._pages[url]
        res = self.fetcher.get(url)
        out: tuple[set[str], list[str]] | None = None
        if res.status == 200 and res.content and not res.redirected_elsewhere:
            page = parse_page(res.content, res.final_url or url, self.cfg)
            out = ({l.target_key for l in page.target_links}, page.internal_samples)
        with self._lock:
            self._pages[url] = out
        return out

    def probe(self, article_url: str, page: PageInfo, link: FoundLink) -> ScopeResult:
        if link.in_article:
            return ScopeResult(SC_INBODY, 0, 0, "Link chèn trong thân bài nên chỉ thuộc bài này")
        if not self.enabled:
            return ScopeResult(SC_SKIP, 0, 0, "Đã tắt kiểm tra phạm vi lặp (--no-scope)")

        parts = urlsplit(article_url)
        home = f"{parts.scheme}://{parts.netloc}/"
        me = url_key(article_url)
        hit_home = hit_cat = has_cat = False
        hit_other = n_other = probed = 0
        pool: list[str] = list(page.internal_samples)

        got = self._page(home)
        if got is not None:
            probed += 1
            hit_home = link.target_key in got[0]
            pool += got[1]
        if page.category_url and url_key(page.category_url) not in (url_key(home), me):
            has_cat = True
            got = self._page(page.category_url)
            if got is not None:
                probed += 1
                hit_cat = link.target_key in got[0]
                pool = got[1] + pool          # bai cung chuyen muc la mau tot nhat

        # "bai khac": uu tien bai cung chuyen muc, bo trung va bo chinh bai dang xet
        seen: set[str] = {me, url_key(home)}
        for cand in pool:
            if n_other >= self.n:
                break
            k = url_key(cand)
            if k in seen:
                continue
            seen.add(k)
            got = self._page(cand)
            if got is None:
                continue
            probed += 1
            n_other += 1
            hit_other += int(link.target_key in got[0])

        found = int(hit_home) + int(hit_cat) + hit_other
        if probed == 0:
            return ScopeResult(SC_SKIP, 0, 0, "Không tải được trang nào khác để so sánh")

        bits = []
        bits.append("trang chủ: " + ("có" if hit_home else "không"))
        if has_cat:
            bits.append("chuyên mục: " + ("có" if hit_cat else "không"))
        if n_other:
            bits.append(f"bài khác: {hit_other}/{n_other}")
        detail = f"Thử {probed} trang cùng site – " + ", ".join(bits)

        if hit_home and (hit_other > 0 or hit_cat):
            label = SC_SITEWIDE
        elif hit_other > 0 or hit_cat or hit_home:
            label = SC_MULTI
        else:
            label = SC_SINGLE
            if link.placement == PL_IN_BOX:
                detail += " (khối nằm trong bài)"
        return ScopeResult(label, probed, found, detail)
