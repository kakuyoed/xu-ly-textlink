# -*- coding: utf-8 -*-
"""Doc file KE HOACH va file DANH SACH DA TRIEN KHAI (xlsx / xls / csv).

Tu dong do dong tieu de va map ten cot tieng Viet -> truong chuan,
nen ban khong can sua lai file goc truoc khi chay.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from .textnorm import clean_space, loose_key, nfc

# --------------------------------------------------------------------------- #
#  Bang alias ten cot  (viet khong dau, chu thuong)
# --------------------------------------------------------------------------- #
PLAN_ALIASES: dict[str, list[str]] = {
    "stt":         ["stt", "#", "###", "so thu tu", "no", "index"],
    "desc_before": ["mo ta truoc", "mota truoc", "text truoc", "truoc", "prefix",
                    "noi dung truoc", "mo ta dau"],
    "keyword":     ["tu khoa", "tu khoa gan link", "tu khoa chinh", "anchor",
                    "anchor text", "keyword", "key", "text gan link"],
    "desc_after":  ["mo ta sau", "mota sau", "text sau", "sau", "suffix",
                    "noi dung sau", "mo ta cuoi"],
    "dofollow":    ["dofollow", "do follow", "follow", "thuoc tinh link", "rel"],
    "target_url":  ["url dich", "link dich", "trang dich", "url target", "target url",
                    "url can gan", "landing page", "url"],
    "qty":         ["so link", "so luong", "so luong link", "sl", "quantity",
                    "so link 250", "so bai"],
}

DEPLOYED_ALIASES: dict[str, list[str]] = {
    "stt":         ["stt", "#", "###", "so thu tu", "no", "index"],
    "article_url": ["link", "link bao", "link bai", "link bai viet", "url bao",
                    "duong dan", "link da dang", "link trien khai", "url bai viet",
                    "link da di", "url"],
    "anchor_hint": ["quang cao", "anchor", "anchor text", "tu khoa", "textlink",
                    "text link", "noi dung quang cao", "key", "tu khoa gan link"],
    "target_url_hint": ["url dich", "link dich", "trang dich", "target url", "url target"],
    "note":        ["ghi chu", "note", "trang thai", "ghi chu khac"],
}


# --------------------------------------------------------------------------- #
#  Cau truc du lieu
# --------------------------------------------------------------------------- #
@dataclass
class PlanRow:
    stt: str = ""
    desc_before: str = ""
    keyword: str = ""
    desc_after: str = ""
    dofollow: bool = True
    target_url: str = ""
    qty: int = 1
    source_row: int = 0

    @property
    def target_key(self) -> str:
        from .textnorm import url_key
        return url_key(self.target_url)

    @property
    def full_sentence(self) -> str:
        """Cau day du theo kich ban: mo ta truoc + tu khoa + mo ta sau."""
        return clean_space(" ".join(
            p for p in (self.desc_before, self.keyword, self.desc_after) if p
        ))


@dataclass
class DeployedRow:
    stt: str = ""
    article_url: str = ""
    anchor_hint: str = ""
    target_url_hint: str = ""
    note: str = ""
    source_row: int = 0
    extra: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
#  Do dong tieu de + map cot
# --------------------------------------------------------------------------- #
def _read_raw(path: str | Path) -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Không tìm thấy file: {p}")
    suf = p.suffix.lower()
    if suf in (".csv", ".txt", ".tsv"):
        sep = "\t" if suf == ".tsv" else None
        last: Exception | None = None
        for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
            try:
                return pd.read_csv(p, header=None, dtype=str, keep_default_na=False,
                                   sep=sep, engine="python", encoding=enc)
            except (UnicodeError, pd.errors.ParserError) as exc:
                last = exc
        raise ValueError(f"Không đọc được file CSV {p.name}: {last}")
    if suf in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(p, header=None, dtype=str, sheet_name=0).fillna("")
    raise ValueError(f"Định dạng file không hỗ trợ: {suf} (dùng .xlsx hoặc .csv)")


def _score_header(cells: list[str], aliases: dict[str, list[str]]) -> int:
    keys = [loose_key(c) for c in cells]
    hit = 0
    for alias_list in aliases.values():
        for a in alias_list:
            if a in keys:
                hit += 1
                break
    return hit


def _find_header_row(df: pd.DataFrame, aliases: dict[str, list[str]],
                     scan: int = 12) -> int:
    best_idx, best_score = 0, -1
    for i in range(min(scan, len(df))):
        cells = [str(x) for x in df.iloc[i].tolist()]
        s = _score_header(cells, aliases)
        if s > best_score:
            best_idx, best_score = i, s
    return best_idx


def _map_columns(header: list[str], aliases: dict[str, list[str]]) -> dict[str, int]:
    keys = [loose_key(h) for h in header]
    used: set[int] = set()
    mapping: dict[str, int] = {}

    # cot "#", "###" (toan ky tu dac biet) -> STT
    if "stt" in aliases:
        for i, h in enumerate(header):
            raw = clean_space(h)
            if raw and set(raw) <= set("#№."):
                mapping["stt"] = i
                used.add(i)
                break

    # vong 1: khop chinh xac, theo thu tu uu tien cua alias
    for field_name, alias_list in aliases.items():
        if field_name in mapping:
            continue
        for a in alias_list:
            for i, k in enumerate(keys):
                if i in used or not k:
                    continue
                if k == a:
                    mapping[field_name] = i
                    used.add(i)
                    break
            if field_name in mapping:
                break

    # vong 2: khop chua cum (vd "so link: 250" chua "so link")
    for field_name, alias_list in aliases.items():
        if field_name in mapping:
            continue
        for a in alias_list:
            for i, k in enumerate(keys):
                if i in used or not k:
                    continue
                if a in k or k in a:
                    mapping[field_name] = i
                    used.add(i)
                    break
            if field_name in mapping:
                break
    return mapping


def _cell(row: pd.Series, mapping: dict[str, int], field_name: str) -> str:
    idx = mapping.get(field_name)
    if idx is None or idx >= len(row):
        return ""
    val = clean_space(nfc(str(row.iloc[idx])))
    if val.lower() == "nan":
        return ""
    # Excel hay tra so nguyen duoi dang "4.0"
    if len(val) > 2 and val.endswith(".0") and val[:-2].lstrip("-").isdigit():
        val = val[:-2]
    return val


def _truthy_follow(value: str) -> bool:
    v = loose_key(value)
    if not v:
        return True
    if v in {"1", "x", "co", "yes", "y", "true", "dofollow", "do follow", "follow"}:
        return True
    if v in {"0", "khong", "no", "n", "false", "nofollow", "no follow"}:
        return False
    return "nofollow" not in v


def _to_int(value: str, default: int = 1) -> int:
    v = clean_space(value).replace(" ", "").replace(",", ".")
    try:
        n = int(float(v))
        return n if n > 0 else default
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------- #
#  API chinh
# --------------------------------------------------------------------------- #
def load_plan(path: str | Path) -> tuple[list[PlanRow], dict[str, int]]:
    df = _read_raw(path)
    hidx = _find_header_row(df, PLAN_ALIASES)
    header = [str(x) for x in df.iloc[hidx].tolist()]
    mapping = _map_columns(header, PLAN_ALIASES)
    if "target_url" not in mapping:
        raise ValueError(
            "File kế hoạch thiếu cột URL đích. Cần một cột tên kiểu 'URL đích' / 'Link đích'."
        )

    rows: list[PlanRow] = []
    for i in range(hidx + 1, len(df)):
        r = df.iloc[i]
        target = _cell(r, mapping, "target_url")
        keyword = _cell(r, mapping, "keyword")
        if not target and not keyword:
            continue
        if not target.lower().startswith(("http://", "https://")):
            continue
        rows.append(PlanRow(
            stt=_cell(r, mapping, "stt") or str(len(rows) + 1),
            desc_before=_cell(r, mapping, "desc_before"),
            keyword=keyword,
            desc_after=_cell(r, mapping, "desc_after"),
            dofollow=_truthy_follow(_cell(r, mapping, "dofollow")),
            target_url=target,   # giu nguyen ban goc; so sanh qua target_key
            qty=_to_int(_cell(r, mapping, "qty"), 1),
            source_row=i + 1,
        ))
    return rows, mapping


def load_deployed(path: str | Path) -> tuple[list[DeployedRow], dict[str, int]]:
    df = _read_raw(path)
    hidx = _find_header_row(df, DEPLOYED_ALIASES)
    header = [str(x) for x in df.iloc[hidx].tolist()]
    mapping = _map_columns(header, DEPLOYED_ALIASES)
    if "article_url" not in mapping:
        raise ValueError(
            "File đối tác thiếu cột link bài báo. Cần một cột tên kiểu 'LINK' / 'Link báo'."
        )

    rows: list[DeployedRow] = []
    for i in range(hidx + 1, len(df)):
        r = df.iloc[i]
        url = _cell(r, mapping, "article_url")
        if not url.lower().startswith(("http://", "https://")):
            continue
        rows.append(DeployedRow(
            stt=_cell(r, mapping, "stt") or str(len(rows) + 1),
            article_url=url,     # giu nguyen de tai dung URL doi tac gui
            anchor_hint=_cell(r, mapping, "anchor_hint"),
            target_url_hint=_cell(r, mapping, "target_url_hint"),
            note=_cell(r, mapping, "note"),
            source_row=i + 1,
        ))
    return rows, mapping
