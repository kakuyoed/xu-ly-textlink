# -*- coding: utf-8 -*-
"""Kiem thu duong mang THAT (requests + tuy chon Playwright) voi mot web server noi bo.

Chay:  python tests/test_live_local.py            (chi requests)
       python tests/test_live_local.py --render   (them trinh duyet an)
"""
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tlcheck.analyzer import Analyzer
from tlcheck.config import load_config
from tlcheck.fetcher import Fetcher
from tlcheck.indexing import IndexChecker
from tlcheck.loader import DeployedRow, PlanRow
from tlcheck.reconcile import reconcile
from tlcheck.scope import ScopeProber

T = "https://techsouth.vn/esco-la-gi/"
BODY = ("<p>Mô hình ESCO giúp doanh nghiệp đầu tư điện mặt trời áp mái mà không cần vốn ban đầu, "
        "đồng thời giảm hóa đơn tiền điện và phát thải.</p>"
        "<p>Năng lượng tái tạo và điện gió tiếp tục được ưu tiên trong quy hoạch điện.</p>") * 3


def page(extra: str = "", head: str = "", side: str = "") -> bytes:
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>ESCO và điện mặt trời</title>{head}"
            f"</head><body><div class='detail-content'><h1>ESCO và điện mặt trời</h1>{BODY}{extra}</div>"
            f"<div class='sidebar'>{side}</div></body></html>").encode("utf-8")


ROUTES = {
    "/bai-ok.html": (200, page(f"<p>Dịch vụ năng lượng <a href='{T}'>ESCO</a> là gì và lợi ích ra sao?</p>"), {}),
    "/bai-js.html": (200, page(side="<div id='tl'></div><script>setTimeout(function(){document.getElementById('tl')"
                                     f".innerHTML='<ul><li><a href=\"{T}\">ESCO</a></li></ul>';}},300);</script>"), {}),
    "/bai-noindex.html": (200, page(f"<p>Dịch vụ năng lượng <a href='{T}'>ESCO</a> là gì?</p>"),
                          {"X-Robots-Tag": "noindex"}),
    "/cu.html": (301, b"", {"Location": "/"}),
    "/vong-1": (302, b"", {"Location": "/vong-2"}),
    "/vong-2": (302, b"", {"Location": "/vong-1"}),
    "/": (200, page(), {}),
    "/robots.txt": (200, b"User-agent: *\nDisallow: /cam/\n", {"Content-Type": "text/plain"}),
    "/cam/bai.html": (200, page(f"<p>Dịch vụ năng lượng <a href='{T}'>ESCO</a> là gì?</p>"), {}),
}


class H(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        status, body, headers = ROUTES.get(self.path.split("?")[0], (404, b"<h1>404 Not Found</h1>", {}))
        self.send_response(status)
        self.send_header("Content-Type", headers.get("Content-Type", "text/html; charset=utf-8"))
        for k, v in headers.items():
            if k != "Content-Type":
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def main() -> int:
    render = "--render" in sys.argv
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    cfg = load_config()
    cfg.raw["http"].update({"delay": 0, "retries": 0, "timeout": 10, "max_redirects": 5})
    if render:
        from tlcheck.render import RenderingFetcher
        fetcher = RenderingFetcher(cfg)
    else:
        fetcher = Fetcher(cfg)
    plan = [PlanRow(stt="1", desc_before="Dịch vụ năng lượng", keyword="ESCO", desc_after="là gì",
                    target_url=T, qty=3)]
    paths = ["/bai-ok.html", "/bai-js.html", "/bai-noindex.html", "/cu.html", "/vong-1",
             "/khong-ton-tai.html", "/cam/bai.html"]
    rows = [DeployedRow(stt=str(i), article_url=base + p, anchor_hint="ESCO")
            for i, p in enumerate(paths, 1)]
    an = Analyzer(cfg, fetcher, plan, IndexChecker(cfg, fetcher, {}, "none"),
                  ScopeProber(cfg, fetcher), check_dest=False)
    checks = an.run(rows)
    reconcile(checks, plan, cfg)
    if hasattr(fetcher, "close"):
        fetcher.close()
    srv.shutdown()

    got = {}
    for c, p in zip(checks, paths):
        codes = sorted(i.code for i in c.issues)
        got[p] = (c.action, codes)
        print(f"{p:<22} http={c.fetch.status:<3} chain={c.fetch.chain_text or c.fetch.error:<28} "
              f"link={'có' if c.link else 'không':<5} idx={c.index.status:<14} → {c.action:<14} {codes}")

    expect = {
        "/bai-ok.html": "GIỮ",
        "/bai-js.html": "GIỮ" if render else "LOẠI KHỎI DANH SÁCH",
        "/bai-noindex.html": "GỠ",
        "/cu.html": "LOẠI KHỎI DANH SÁCH",
        "/vong-1": "LOẠI KHỎI DANH SÁCH",
        "/khong-ton-tai.html": "LOẠI KHỎI DANH SÁCH",
        "/cam/bai.html": "GỠ",
    }
    bad = [(p, got[p][0], want) for p, want in expect.items() if not got[p][0].startswith(want)]
    assert "NOINDEX" in got["/bai-noindex.html"][1] and "NOINDEX" in got["/cam/bai.html"][1]
    assert "HTTP_4XX" in got["/khong-ton-tai.html"][1] and "HTTP_DEAD" in got["/vong-1"][1]
    assert "NO_LINK" in got["/cu.html"][1]
    if bad:
        print("SAI:", bad)
        return 1
    print("\nOK – đường mạng thật cho kết quả đúng" + (" (có render)" if render else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
