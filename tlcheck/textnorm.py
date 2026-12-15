# -*- coding: utf-8 -*-
"""Chuan hoa van ban tieng Viet va URL de so khop anchor / link dich."""
from __future__ import annotations

import difflib
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

# ---------------------------------------------------------------- van ban ---

_PUNCT_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_SPACE_RE = re.compile(r"\s+", flags=re.UNICODE)


def clean_space(text: str | None) -> str:
    """Gop moi loai khoang trang (ke ca \\xa0, zero-width) thanh 1 dau cach."""
    if not text:
        return ""
    text = text.replace(" ", " ").replace("​", "").replace("﻿", "")
    return _SPACE_RE.sub(" ", text).strip()


def nfc(text: str | None) -> str:
    """Chuan hoa Unicode NFC - file Excel hay tron NFC/NFD voi tieng Viet."""
    return unicodedata.normalize("NFC", text or "")


def norm_key(text: str | None) -> str:
    """Khoa so sanh: NFC + thuong + bo dau cau + gop khoang trang (GIU dau tieng Viet)."""
    t = nfc(text).lower()
    t = _PUNCT_RE.sub(" ", t)
    return clean_space(t)


def strip_accents(text: str | None) -> str:
    """Bo dau tieng Viet (d/D van giu nguyen -> xu ly rieng)."""
    t = nfc(text).replace("đ", "d").replace("Đ", "D")
    t = unicodedata.normalize("NFD", t)
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", t)


def loose_key(text: str | None) -> str:
    """Khoa so sanh long: bo dau + thuong + bo dau cau."""
    return strip_accents(norm_key(text))


def similarity(a: str | None, b: str | None) -> float:
    """Ty le giong nhau 0..1 giua 2 chuoi (so tren khoa long)."""
    ka, kb = loose_key(a), loose_key(b)
    if not ka and not kb:
        return 1.0
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    return difflib.SequenceMatcher(None, ka, kb).ratio()


def contains_phrase(haystack: str | None, needle: str | None) -> bool:
    """Kiem tra cum tu xuat hien trong van ban (so tren khoa long, bien tu)."""
    kh, kn = loose_key(haystack), loose_key(needle)
    if not kn:
        return False
    return f" {kn} " in f" {kh} "


def word_count(text: str | None) -> int:
    return len(clean_space(text).split()) if text else 0


# -------------------------------------------------------------------- URL ---

_TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "msclkid", "ref", "src", "spm", "zarsrc")


def norm_url(url: str | None, *, keep_query: bool = True) -> str:
    """Chuan hoa URL de so sanh: ha host, bo www, bo fragment, bo tham so tracking,
    bo dau / cuoi (tru khi la trang chu)."""
    if not url:
        return ""
    url = clean_space(url)
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url.lower()

    scheme = (parts.scheme or "https").lower()
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if parts.port and parts.port not in (80, 443):
        host = f"{host}:{parts.port}"

    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")

    query = ""
    if keep_query and parts.query:
        kept = [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith(_TRACKING_PREFIXES)
        ]
        query = urlencode(kept)

    return urlunsplit((scheme, host, path, query, ""))


def url_key(url: str | None) -> str:
    """Khoa so sanh URL: bo luon scheme (http/https coi la mot)."""
    n = norm_url(url)
    return re.sub(r"^https?://", "", n)


def registrable_domain(url_or_host: str | None) -> str:
    """Lay domain chinh (bo www va sub-domain pho bien). Du dung cho bao VN."""
    if not url_or_host:
        return ""
    s = clean_space(url_or_host)
    if "://" in s:
        host = urlsplit(s).hostname or ""
    else:
        host = s.split("/")[0]
    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    # ten mien cap 2 pho bien: .com.vn, .net.vn, .org.vn, .gov.vn, .edu.vn, .co.uk...
    second_level = {"com", "net", "org", "gov", "edu", "co", "ac", "biz", "info"}
    if len(parts) >= 3 and parts[-2] in second_level and len(parts[-1]) <= 3:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def same_site(url_a: str | None, url_b: str | None) -> bool:
    da, db = registrable_domain(url_a), registrable_domain(url_b)
    return bool(da) and da == db
