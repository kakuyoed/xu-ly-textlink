# -*- coding: utf-8 -*-
"""Kiem tra kha nang index cua bai bao.

Thu tu uu tien:
  1. Ket qua ban tu nhap tay (file --index-file)
  2. Tin hieu chan index ngay tren trang: meta robots noindex, X-Robots-Tag, robots.txt
  3. Tra cuu Google qua API (serper.dev hoac Google Custom Search) neu co cau hinh
  4. Khong co gi -> "Chưa kiểm tra" + kem san link truy van site: de bam kiem tra tay
"""
from __future__ import annotations

import os
import threading
import urllib.robotparser
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus, urlsplit

import requests

from .config import Config
from .extractor import PageInfo
from .fetcher import Fetcher, FetchResult
from .textnorm import loose_key, url_key

IDX_YES = "Đã index"
IDX_NO = "Chưa index"
IDX_BLOCKED = "Bị chặn index"
IDX_UNKNOWN = "Chưa kiểm tra"
IDX_ERROR = "Lỗi khi kiểm tra"


@dataclass
class IndexResult:
    status: str = IDX_UNKNOWN
    source: str = ""
    detail: str = ""
    query_url: str = ""

    @property
    def is_bad(self) -> bool:
        return self.status in (IDX_NO, IDX_BLOCKED)


def site_query_url(article_url: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus("site:" + url_key(article_url))


def load_manual_index(path: str | Path) -> dict[str, bool]:
    """Doc file ket qua index nhap tay: 1 cot link + 1 cot index (co/khong, 1/0, x, yes/no)."""
    from .loader import _read_raw  # dung chung bo doc file

    df = _read_raw(path)
    out: dict[str, bool] = {}
    yes = {"1", "x", "co", "yes", "y", "true", "da index", "index", "indexed", "ok"}
    no = {"0", "khong", "no", "n", "false", "chua index", "noindex", "chua", "not indexed"}
    for i in range(len(df)):
        cells = [str(c).strip() for c in df.iloc[i].tolist()]
        url = next((c for c in cells if c.lower().startswith(("http://", "https://"))
                    and "google.com/search" not in c), "")
        if not url:
            continue
        for c in cells:
            k = loose_key(c)
            if k in yes:
                out[url_key(url)] = True
                break
            if k in no:
                out[url_key(url)] = False
                break
    return out


class IndexChecker:
    def __init__(self, cfg: Config, fetcher: Fetcher, manual: dict[str, bool] | None = None,
                 provider: str | None = None):
        self.cfg = cfg
        self.fetcher = fetcher
        self.manual = manual or {}
        self.provider = (provider or cfg.index_provider or "none").lower()
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._lock = threading.Lock()
        self._api_dead = ""       # ghi lai loi API de khong goi lap lai vo ich

    # ------------------------------------------------------------ robots ---
    def _robots_for(self, url: str) -> urllib.robotparser.RobotFileParser | None:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        with self._lock:
            if base in self._robots:
                return self._robots[base]
        res = self.fetcher.get(base + "/robots.txt")
        rp: urllib.robotparser.RobotFileParser | None = None
        if res.status == 200 and res.content and b"<html" not in res.content[:500].lower():
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(res.content.decode("utf-8", errors="ignore").splitlines())
        with self._lock:
            self._robots[base] = rp
        return rp

    def robots_allows(self, url: str) -> bool:
        try:
            rp = self._robots_for(url)
            return True if rp is None else rp.can_fetch("Googlebot", url)
        except Exception:
            return True

    # --------------------------------------------------------------- API ---
    def _serper(self, article_url: str) -> IndexResult:
        key = os.environ.get("SERPER_API_KEY", "")
        if not key:
            return IndexResult(IDX_UNKNOWN, "serper", "Chưa đặt biến môi trường SERPER_API_KEY")
        r = requests.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": key, "Content-Type": "application/json"},
            json={"q": "site:" + url_key(article_url), "gl": "vn", "hl": "vi", "num": 10},
            timeout=25,
        )
        if r.status_code != 200:
            self._api_dead = f"Serper trả HTTP {r.status_code}"
            return IndexResult(IDX_ERROR, "serper", self._api_dead)
        links = [o.get("link", "") for o in (r.json().get("organic") or [])]
        return self._judge(article_url, links, "Google (serper.dev)")

    def _google_cse(self, article_url: str) -> IndexResult:
        key = os.environ.get("GOOGLE_CSE_KEY", "")
        cx = os.environ.get("GOOGLE_CSE_CX", "")
        if not key or not cx:
            return IndexResult(IDX_UNKNOWN, "google_cse", "Chưa đặt GOOGLE_CSE_KEY / GOOGLE_CSE_CX")
        r = requests.get(
            "https://www.googleapis.com/customsearch/v1",
            params={"key": key, "cx": cx, "q": "site:" + url_key(article_url), "num": 10},
            timeout=25,
        )
        if r.status_code != 200:
            self._api_dead = f"Google CSE trả HTTP {r.status_code}"
            return IndexResult(IDX_ERROR, "google_cse", self._api_dead)
        links = [o.get("link", "") for o in (r.json().get("items") or [])]
        return self._judge(article_url, links, "Google Custom Search")

    @staticmethod
    def _judge(article_url: str, links: list[str], source: str) -> IndexResult:
        key = url_key(article_url)
        for l in links:
            k = url_key(l)
            if k == key or k.startswith(key) or key.startswith(k + "?"):
                return IndexResult(IDX_YES, source, "Tìm thấy đúng URL trong kết quả site:")
        if links:
            return IndexResult(IDX_NO, source,
                               "Truy vấn site: có kết quả nhưng không phải URL này")
        return IndexResult(IDX_NO, source, "Truy vấn site: không trả kết quả nào")

    # -------------------------------------------------------------- main ---
    def check(self, article_url: str, fetch: FetchResult | None, page: PageInfo | None) -> IndexResult:
        q = site_query_url(article_url)

        m = self.manual.get(url_key(article_url))
        if m is not None:
            return IndexResult(IDX_YES if m else IDX_NO, "Nhập tay", "Theo file index bạn cung cấp", q)

        if fetch is not None and fetch.status and fetch.status != 200:
            return IndexResult(IDX_UNKNOWN, "", "Trang không trả mã 200 nên không xét index", q)

        if page is not None and page.noindex:
            return IndexResult(IDX_BLOCKED, "Trên trang",
                               f"Thẻ meta robots: \"{page.meta_robots}\"", q)
        if fetch is not None and "noindex" in (fetch.x_robots or "").lower():
            return IndexResult(IDX_BLOCKED, "Trên trang",
                               f"Header X-Robots-Tag: {fetch.x_robots}", q)
        if not self.robots_allows(article_url):
            return IndexResult(IDX_BLOCKED, "robots.txt",
                               "robots.txt chặn Googlebot thu thập URL này", q)

        if self.provider in ("serper", "google_cse") and not self._api_dead:
            try:
                res = self._serper(article_url) if self.provider == "serper" \
                    else self._google_cse(article_url)
            except Exception as exc:  # loi mang / JSON
                self._api_dead = f"{type(exc).__name__}"
                res = IndexResult(IDX_ERROR, self.provider, f"Lỗi gọi API: {type(exc).__name__}")
            res.query_url = q
            return res
        if self._api_dead:
            return IndexResult(IDX_ERROR, self.provider, self._api_dead, q)

        return IndexResult(IDX_UNKNOWN, "", "Chưa cấu hình kiểm tra index tự động – bấm link để kiểm tra tay", q)
