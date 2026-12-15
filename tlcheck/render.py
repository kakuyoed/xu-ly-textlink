# -*- coding: utf-8 -*-
"""Tuy chon --render: mo trang bang trinh duyet an (Playwright) khi HTML goc khong co link.

Nhieu bao chen khoi textlink bang JavaScript (ad server). Doc HTML goc se khong thay link,
nen voi nhung trang do cong cu mo bang Chromium, cho JS chay xong roi moi doc.

Cai dat (mot lan):
    pip install playwright
    playwright install chromium
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

from .config import Config
from .extractor import parse_page
from .fetcher import Fetcher, FetchResult


class RenderingFetcher(Fetcher):
    def __init__(self, cfg: Config):
        super().__init__(cfg)
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError as exc:
            raise SystemExit(
                "Chế độ --render cần Playwright. Cài bằng:\n"
                "    pip install playwright\n    playwright install chromium"
            ) from exc
        # Playwright (sync) chi dung duoc trong luong da tao ra no -> 1 luong rieng phuc vu render
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="render")
        self._pw = None
        self._browser = None
        self.rendered = 0

    # ---- chay trong luong render
    def _ensure(self):
        if self._browser is None:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            exe = os.environ.get("TLCHECK_CHROMIUM") or None
            self._browser = self._pw.chromium.launch(headless=True, executable_path=exe)
        return self._browser

    def _render(self, url: str) -> bytes:
        browser = self._ensure()
        ctx = browser.new_context(user_agent=self._headers["User-Agent"], locale="vi-VN",
                                  ignore_https_errors=not self.verify)
        page = ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=int(self.timeout * 1000))
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            # cuon xuong de kich hoat cac khoi tai tre (lazy-load)
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            page.wait_for_timeout(1200)
            return page.content().encode("utf-8")
        finally:
            ctx.close()

    # ---- giao dien cong khai
    def get_article(self, url: str) -> FetchResult:
        res = self.get(url)
        if res.status != 200 or not res.content or not res.is_html:
            return res
        # HTML goc da co the <a> that su tro ve site dich -> khong can render.
        # (Phai boc tach that, vi chuoi href co the chi nam trong <script>.)
        if parse_page(res.content, res.final_url or url, self.cfg).target_links:
            return res
        try:
            html = self._pool.submit(self._render, res.final_url or url).result(timeout=self.timeout + 30)
        except Exception as exc:
            res.error = f"Không render được bằng trình duyệt ({type(exc).__name__})"
            return res
        self.rendered += 1
        res.content = html
        res.content_type = "text/html; charset=utf-8"
        return res

    def close(self) -> None:
        def _stop():
            if self._browser is not None:
                self._browser.close()
            if self._pw is not None:
                self._pw.stop()
        try:
            self._pool.submit(_stop).result(timeout=20)
        except Exception:
            pass
        self._pool.shutdown(wait=False)
