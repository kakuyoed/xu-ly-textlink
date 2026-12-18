# -*- coding: utf-8 -*-
"""Tai trang: ghi lai ma HTTP, chuoi redirect, co gian cach theo tung domain."""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import shutil
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter

from .config import Config
from .textnorm import url_key


@dataclass
class FetchResult:
    url: str
    final_url: str = ""
    status: int = 0                      # 0 = khong ket noi duoc
    chain: list[tuple[int, str]] = field(default_factory=list)  # [(ma, url), ...]
    content: bytes = b""
    content_type: str = ""
    x_robots: str = ""
    error: str = ""
    elapsed: float = 0.0

    @property
    def ok(self) -> bool:
        return self.status == 200

    @property
    def redirect_count(self) -> int:
        return max(0, len(self.chain) - 1)

    @property
    def redirected_elsewhere(self) -> bool:
        """Redirect sang URL khac han (khong tinh http->https, www, dau / cuoi)."""
        return bool(self.final_url) and url_key(self.final_url) != url_key(self.url)

    @property
    def chain_text(self) -> str:
        if not self.chain:
            return self.error or ""
        return " → ".join(f"{code}" for code, _ in self.chain)

    @property
    def is_html(self) -> bool:
        return (not self.content_type) or ("html" in self.content_type.lower())


class Fetcher:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.timeout = float(cfg.http("timeout", 25))
        self.retries = int(cfg.http("retries", 2))
        self.delay = float(cfg.http("delay", 0.4))
        self.verify = bool(cfg.http("verify_ssl", True))
        self.max_redirects = int(cfg.http("max_redirects", 8))
        self._local = threading.local()
        self._host_locks: dict[str, threading.Lock] = {}
        self._host_last: dict[str, float] = {}
        self._guard = threading.Lock()
        self._cache: dict[str, FetchResult] = {}
        self._disk: Path | None = None
        self._disk_read = False
        self._fresh: set[str] = set()
        self._headers = {
            "User-Agent": cfg.http("user_agent", "Mozilla/5.0"),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.6",
            "Cache-Control": "no-cache",
        }

    # moi luong 1 session rieng (requests.Session khong an toan da luong)
    def _session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.headers.update(self._headers)
            s.max_redirects = self.max_redirects
            adapter = HTTPAdapter(pool_connections=16, pool_maxsize=16)
            s.mount("http://", adapter)
            s.mount("https://", adapter)
            self._local.session = s
        return s

    def _throttle(self, host: str) -> None:
        with self._guard:
            lock = self._host_locks.setdefault(host, threading.Lock())
        with lock:
            wait = self.delay - (time.monotonic() - self._host_last.get(host, 0.0))
            if wait > 0:
                time.sleep(wait)
            self._host_last[host] = time.monotonic()

    # ------------------------------------------------------ bo nho dem tren dia
    def use_disk_cache(self, folder: str | Path, fresh: list[str] | None = None) -> None:
        """Luu moi lan tai ra dia. Khi fresh != None (kiem tra lai mot so link): chi tai lai
        cac URL trong fresh, cac URL khac lay tu lan chay truoc de ket qua khong bi xao tron."""
        self._disk = Path(folder)
        self._disk_read = fresh is not None
        self._fresh = {url_key(u) for u in (fresh or [])}
        if not self._disk_read and self._disk.exists():
            shutil.rmtree(self._disk)
        self._disk.mkdir(parents=True, exist_ok=True)

    def _disk_path(self, key: str) -> Path:
        assert self._disk is not None
        return self._disk / (hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json.gz")

    def _disk_load(self, url: str, key: str) -> FetchResult | None:
        if self._disk is None or not self._disk_read or url_key(url) in self._fresh:
            return None
        p = self._disk_path(key)
        if not p.exists():
            return None
        try:
            d = json.loads(gzip.decompress(p.read_bytes()))
            d["content"] = base64.b64decode(d.get("content") or "")
            d["chain"] = [tuple(x) for x in d.get("chain") or []]
            return FetchResult(**d)
        except Exception:
            return None

    def _disk_save(self, key: str, res: FetchResult) -> None:
        if self._disk is None:
            return
        d = asdict(res)
        d["content"] = base64.b64encode(res.content).decode("ascii")
        try:
            self._disk_path(key).write_bytes(gzip.compress(json.dumps(d).encode("utf-8"), 5))
        except OSError:
            pass

    def get(self, url: str, *, use_cache: bool = True, variant: str = "") -> FetchResult:
        key = url + variant
        if use_cache and key in self._cache:
            return self._cache[key]
        res = self._disk_load(url, key)
        if res is None:
            res = self._get(url)
            self._disk_save(key, res)
        if use_cache:
            self._cache[key] = res
        return res

    def get_article(self, url: str) -> FetchResult:
        """Tai 1 bai bao trong danh sach doi tac. Lop con co the ghi de (vd: dung trinh duyet)."""
        return self.get(url)

    def _get(self, url: str) -> FetchResult:
        host = urlsplit(url).hostname or ""
        last_err = ""
        for attempt in range(self.retries + 1):
            self._throttle(host)
            t0 = time.monotonic()
            try:
                resp = self._session().get(
                    url, timeout=self.timeout, allow_redirects=True,
                    verify=self.verify, stream=False,
                )
                chain = [(h.status_code, h.url) for h in resp.history]
                chain.append((resp.status_code, resp.url))
                result = FetchResult(
                    url=url,
                    final_url=resp.url,
                    status=resp.status_code,
                    chain=chain,
                    content=resp.content or b"",
                    content_type=resp.headers.get("Content-Type", ""),
                    x_robots=resp.headers.get("X-Robots-Tag", ""),
                    elapsed=time.monotonic() - t0,
                )
                # 5xx / 429: thu lai; con lai tra ve luon
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    last_err = f"HTTP {resp.status_code}"
                    time.sleep(1.5 * (attempt + 1))
                    continue
                return result
            except requests.exceptions.TooManyRedirects:
                return FetchResult(url=url, status=0, error="Redirect lòng vòng (quá nhiều lần chuyển hướng)",
                                   elapsed=time.monotonic() - t0)
            except requests.exceptions.SSLError as exc:
                last_err = f"Lỗi SSL: {type(exc).__name__}"
            except requests.exceptions.ConnectTimeout:
                last_err = "Hết thời gian kết nối"
            except requests.exceptions.ReadTimeout:
                last_err = "Hết thời gian chờ phản hồi"
            except requests.exceptions.ConnectionError as exc:
                last_err = f"Không kết nối được ({type(exc).__name__})"
            except requests.exceptions.RequestException as exc:
                last_err = f"Lỗi tải trang: {type(exc).__name__}"
            if attempt < self.retries:
                time.sleep(1.5 * (attempt + 1))
        return FetchResult(url=url, status=0, error=last_err or "Không tải được trang")
