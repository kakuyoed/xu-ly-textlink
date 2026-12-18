# -*- coding: utf-8 -*-
"""Xuat bao cao Excel: Tong quan, Chi tiet tung link, Theo ke hoach, 2 danh sach gui doi tac."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import xlsxwriter

from .analyzer import LinkCheck, SEV_INFO, SEV_WARN
from .config import Config
from .extractor import PL_HEADER, PL_IN_BOX, PL_IN_LINE, PL_IN_TEXT
from .fetcher import FetchResult
from .reconcile import (ACT_DROP, ACT_DUP, ACT_KEEP, ACT_MANUAL, ACT_REMOVE, ACT_TOPUP, PlanStat,
                        RemoveRequest, Summary, TopupRequest, removal_requests, topup_requests)
from .textnorm import clean_space

ACTION_COLORS = {
    ACT_KEEP: ("#E3F4E1", "#1E6B2B"),
    ACT_REMOVE: ("#F8D7DA", "#8A1C25"),
    ACT_DROP: ("#FFE0C2", "#8A4300"),
    ACT_MANUAL: ("#DCEBFA", "#17497A"),
    ACT_DUP: ("#E9ECEF", "#444C55"),
    ACT_TOPUP: ("#FFE0C2", "#8A4300"),
}
ACTION_ORDER = [ACT_REMOVE, ACT_DROP, ACT_MANUAL, ACT_DUP, ACT_KEEP]
ISSUE_LABELS: dict[str, str] = {}

PLACE_IN_ARTICLE = "Trong nội dung bài"
PLACE_OTHER = "Ngoài bài (chưa rõ khối)"


# --------------------------------------------------------------------------- #
class _Book:
    """Boc xlsxwriter: dinh dang dung chung + ham ghi bang."""

    def __init__(self, path: Path):
        self.wb = xlsxwriter.Workbook(str(path), {"strings_to_urls": False})
        base = {"font_name": "Arial", "font_size": 10, "valign": "top"}
        f = self.wb.add_format
        self.f_title = f({**base, "bold": True, "font_size": 15, "font_color": "#1F3864"})
        self.f_sub = f({**base, "italic": True, "font_color": "#5B6570"})
        self.f_h = f({**base, "bold": True, "font_color": "#FFFFFF", "bg_color": "#1F4E79",
                      "border": 1, "border_color": "#C9D1D9", "text_wrap": True,
                      "valign": "vcenter", "align": "center"})
        self.f_sec = f({**base, "bold": True, "font_size": 11, "font_color": "#1F3864",
                        "bottom": 2, "bottom_color": "#1F4E79"})
        self.f_cell = f({**base, "border": 1, "border_color": "#D9DEE3", "text_wrap": True})
        self.f_num = f({**base, "border": 1, "border_color": "#D9DEE3", "align": "center"})
        self.f_link = f({**base, "border": 1, "border_color": "#D9DEE3", "text_wrap": True,
                         "font_color": "#0B5CAD", "underline": 1})
        self.f_k = f({**base, "bold": True, "bg_color": "#F2F5F8", "border": 1,
                      "border_color": "#D9DEE3", "text_wrap": True})
        self.f_v = f({**base, "border": 1, "border_color": "#D9DEE3", "align": "center",
                      "bold": True, "font_size": 11})
        self.f_note = f({**base, "text_wrap": True, "font_color": "#3A424A"})
        self.f_bad = f({**base, "border": 1, "border_color": "#D9DEE3", "align": "center",
                        "bg_color": "#F8D7DA", "font_color": "#8A1C25", "bold": True})
        self.f_good = f({**base, "border": 1, "border_color": "#D9DEE3", "align": "center",
                         "bg_color": "#E3F4E1", "font_color": "#1E6B2B", "bold": True})
        self.f_warn = f({**base, "border": 1, "border_color": "#D9DEE3", "align": "center",
                         "bg_color": "#FFF3CD", "font_color": "#7A5B00", "bold": True})
        self.f_act = {
            k: f({**base, "border": 1, "border_color": "#D9DEE3", "bold": True, "align": "center",
                  "valign": "vcenter", "text_wrap": True, "bg_color": bg, "font_color": fg})
            for k, (bg, fg) in ACTION_COLORS.items()
        }

    def table(self, ws, top: int, headers: list[tuple[str, int]], rows: list[list],
              kinds: list[str] | None = None, freeze: bool = True, row_height: float | None = None):
        """kinds[i]: 'text' | 'num' | 'url' | 'action' | 'state'."""
        kinds = kinds or ["text"] * len(headers)
        for ci, (name, width) in enumerate(headers):
            ws.write(top, ci, name, self.f_h)
            ws.set_column(ci, ci, width)
        ws.set_row(top, 32)
        for ri, row in enumerate(rows, start=top + 1):
            if row_height:
                ws.set_row(ri, row_height)
            for ci, val in enumerate(row):
                kind = kinds[ci] if ci < len(kinds) else "text"
                if val is None:
                    val = ""
                if kind == "url" and isinstance(val, str) and val.startswith("http"):
                    if len(val) <= 2000:
                        ws.write_url(ri, ci, val, self.f_link, string=val[:250])
                    else:
                        ws.write_string(ri, ci, val, self.f_cell)
                elif kind == "num":
                    if isinstance(val, (int, float)):
                        ws.write_number(ri, ci, val, self.f_num)
                    else:
                        ws.write_string(ri, ci, str(val), self.f_num)
                elif kind == "action":
                    ws.write_string(ri, ci, str(val), self.f_act.get(str(val), self.f_cell))
                elif kind == "state":
                    s = str(val)
                    fmt = self.f_num
                    up = s.upper()
                    if not s:
                        fmt = self.f_num
                    elif up.startswith(("THIẾU", "ANCHOR", "URL", "NGỮ CẢNH", "KHÔNG", "LỖI", "NOFOLLOW")) \
                            or up[:1] in ("4", "5"):
                        fmt = self.f_bad
                    elif up.startswith(("ĐỦ", "ĐÚNG", "200", "CÓ", "KHỚP CHỦ ĐỀ", "DOFOLLOW")):
                        fmt = self.f_good
                    else:
                        fmt = self.f_warn
                    ws.write_string(ri, ci, s, fmt)
                else:
                    ws.write_string(ri, ci, str(val), self.f_cell)
        if rows:
            ws.autofilter(top, 0, top + len(rows), len(headers) - 1)
        if freeze:
            ws.freeze_panes(top + 1, 2)

    def close(self):
        self.wb.close()


# --------------------------------------------------------------------------- #
def http_text(fr: FetchResult | None) -> str:
    """Cot 'Ma HTTP': ma dau tien, kem ma cuoi neu co chuyen huong (vd 301 → 200)."""
    if fr is None:
        return "Lỗi kết nối"
    if fr.status == 0:
        return "Redirect lòng vòng" if fr.error.startswith("Redirect lòng vòng") else "Lỗi kết nối"
    if fr.redirected_elsewhere and fr.chain:
        return f"{fr.chain[0][0]} → {fr.status}"
    return str(fr.status)


_http_text = http_text


def placement_text(c: LinkCheck) -> str:
    if c.link is None:
        return ""
    pl = c.link.placement
    if pl in (PL_IN_TEXT, PL_IN_LINE, PL_IN_BOX):
        return PLACE_IN_ARTICLE
    if pl == PL_HEADER:
        return PLACE_OTHER
    return pl


def rel_text(c: LinkCheck) -> str:
    lk = c.link
    if lk is None:
        return ""
    rel = clean_space(lk.rel)
    if lk.nofollow:
        if rel and rel.lower() != "nofollow":
            return f'nofollow (rel="{rel}")'
        return "nofollow" if rel else "nofollow (meta robots của trang)"
    return f'dofollow (rel="{rel}")' if rel else "dofollow"


def link_fields(c: LinkCheck) -> dict:
    """Mot dong bao cao chi tiet (dung chung cho Excel va giao dien web)."""
    fr, lk = c.fetch, c.link
    stop = c.action in (ACT_DROP, ACT_MANUAL, ACT_DUP)
    new_url = fr.final_url if (fr is not None and fr.redirected_elsewhere and fr.status == 200) else ""
    has_link = ""
    if fr is not None and fr.status == 200 and not c.has("SOFT_404"):
        has_link = "Có" if lk is not None else "Không"
    shown = [i for i in c.issues if i.code not in ("REDIRECT", "DUPLICATE")]
    return {
        "stt": c.row.stt,
        "url": c.row.article_url,
        "http": http_text(fr),
        "newUrl": new_url,
        "action": c.action,
        "todo": c.action_detail if c.action != ACT_DROP else "",
        "hasLink": has_link,
        "placement": "" if stop else placement_text(c),
        "anchorFull": "" if stop or lk is None else clean_space(f"{lk.context_before} {lk.anchor} {lk.context_after}"),
        "anchor": "" if stop or lk is None else lk.anchor,
        "target": "" if stop or lk is None else lk.target_url,
        "planOk": "" if stop else c.plan_ok_text,
        "planStt": c.plan.stt if (c.plan is not None and not stop) else "",
        "dest": "" if stop else c.dest_text,
        "rel": "" if stop else rel_text(c),
        "topic": "" if stop else c.topic_verdict,
        "issues": "" if stop else "\n".join(f"- {i.text}" for i in shown),
        "domain": c.domain,
    }


LINK_COLUMNS = [
    ("stt", "STT", 6, "num"), ("url", "Link báo", 46, "url"), ("http", "Mã HTTP", 11, "state"),
    ("newUrl", "Link báo mới", 34, "url"), ("action", "Đề xuất", 16, "action"),
    ("todo", "Việc cần làm", 46, "text"), ("hasLink", "Có link về site?", 10, "state"),
    ("placement", "Vị trí đặt link", 18, "text"), ("anchorFull", "Anchor thực tế trên trang", 36, "text"),
    ("anchor", "Anchor gắn link", 26, "text"), ("target", "URL đích", 40, "url"),
    ("planOk", "Đúng kế hoạch?", 20, "state"), ("dest", "Trạng thái link đích", 12, "state"),
    ("rel", "Rel", 18, "state"), ("topic", "Nhận định chủ đề", 14, "state"),
    ("issues", "Vấn đề phát hiện", 60, "text"),
]

PLAN_COLUMNS = [
    ("stt", "STT", 6, "num"), ("before", "Mô tả trước", 16, "text"), ("keyword", "Từ khóa", 30, "text"),
    ("after", "Mô tả sau", 16, "text"), ("target", "URL đích", 42, "url"), ("qty", "Kế hoạch", 9, "num"),
    ("actual", "Thực tế", 9, "num"), ("valid", "Hợp lệ", 9, "num"), ("remove", "Gỡ", 7, "num"),
    ("shortage", "Thiếu", 8, "num"), ("surplus", "Dư", 7, "num"), ("status", "Kết luận", 34, "state"),
]

REMOVE_COLUMNS = [
    ("n", "STT", 6, "num"), ("kind", "Yêu cầu", 18, "action"), ("article", "Link báo", 52, "url"),
    ("anchor", "Anchor", 32, "text"), ("target", "URL đích", 44, "url"), ("reason", "Lý do", 64, "text"),
]


def topup_columns(total: int) -> list:
    """Giong file ke hoach ban dau (STT, Mo ta truoc, Tu khoa, Mo ta sau, Dofollow, URL dich, So link)."""
    return [("n", "STT", 6, "num"), ("before", "Mô tả trước", 18, "text"), ("keyword", "Từ khóa", 34, "text"),
            ("after", "Mô tả sau", 18, "text"), ("dofollow", "Dofollow", 10, "num"),
            ("target", "URL đích", 50, "url"), ("qty", f"Số link: {total}", 11, "num"),
            ("note", "Ghi chú", 52, "text")]


def plan_fields(st: PlanStat) -> dict:
    p = st.plan
    return {"stt": p.stt, "before": p.desc_before, "keyword": p.keyword, "after": p.desc_after,
            "target": p.target_url, "qty": p.qty, "actual": st.actual, "valid": st.valid,
            "remove": st.to_remove, "shortage": st.shortage, "surplus": st.surplus, "status": st.status}


def removal_fields(reqs: list[RemoveRequest]) -> list[dict]:
    return [{"n": i, "kind": r.kind, "article": r.article, "anchor": r.anchor, "target": r.target,
             "reason": r.reason, "stt": r.stt} for i, r in enumerate(reqs, 1)]


def topup_fields(reqs: list[TopupRequest]) -> list[dict]:
    return [{"n": i, "before": r.before, "keyword": r.keyword, "after": r.after, "dofollow": 1 if r.dofollow else 0,
             "target": r.target, "qty": r.qty, "note": r.note, "planStt": r.plan_stt} for i, r in enumerate(reqs, 1)]


def conclusions(sm: Summary, stats: list[PlanStat]) -> list[str]:
    out = [f"Đạt {sm.fulfilled}/{sm.plan_total} link theo kế hoạch"
           + (f", thiếu {sm.shortage_total} link ở {sm.topup_rows} anchor (cần bù bằng gói mới)" if sm.shortage_total else "")
           + (f", dư {sm.surplus_total} link" if sm.surplus_total else "") + "."]
    out.append(f"Giữ {sm.keep} link đạt yêu cầu.")
    if sm.remove:
        out.append(f"{sm.remove} link phải gỡ (sai anchor/ngữ cảnh/URL đích, link đích lỗi, sai chủ đề, link ẩn, nofollow"
                   + (f"; {sm.trim} link gỡ vì dư vượt ngưỡng +{sm.tolerance}/anchor" if sm.trim else "") + ").")
    if sm.drop:
        out.append(f"{sm.drop} bài loại khỏi danh sách (bài lỗi 4xx hoặc không có link về site).")
    if sm.shortage_total:
        out.append(f"Cần bù {sm.shortage_total} link mới cho {sm.topup_rows} anchor (danh sách 2, cùng định dạng file kế hoạch).")
    if sm.manual:
        out.append(f"{sm.manual} bài chưa kiểm tra được (lỗi 5xx hoặc không kết nối): nên kiểm tra lại trước khi gửi đối tác.")
    return out


_conclusions = conclusions


def _write_table(book: _Book, ws, top: int, cols, rows: list[dict], freeze_cols: int = 2) -> None:
    book.table(ws, top, [(h, w) for _, h, w, _ in cols], [[r.get(k, "") for k, _, _, _ in cols] for r in rows],
               [k for _, _, _, k in cols], freeze=False)
    ws.freeze_panes(top + 1, freeze_cols)


def write_excel(path: str | Path, checks: list[LinkCheck], stats: list[PlanStat], sm: Summary,
                cfg: Config, targets: dict | None = None, inputs: dict | None = None) -> Path:
    path = Path(path)
    book = _Book(path)

    ws = book.wb.add_worksheet("Tổng quan")
    ws.set_column(0, 0, 34)
    ws.set_column(1, 1, 14)
    ws.set_column(2, 2, 70)
    ws.write(0, 0, f"Kết quả rà soát textlink báo – {cfg.target_domain}", book.f_title)
    sub = f"Ngày rà soát: {datetime.now():%d/%m/%Y %H:%M}"
    if inputs:
        sub += f" · Kế hoạch: {inputs.get('plan', '')} · Danh sách đối tác: {inputs.get('deployed', '')}"
    ws.write(1, 0, sub, book.f_sub)
    kpis = [("Link theo kế hoạch", sm.plan_total), ("Đối tác báo đã đi", sm.reported),
            ("Đạt theo kế hoạch", sm.fulfilled), ("Giữ", sm.keep), ("Gỡ", sm.remove),
            ("  trong đó gỡ vì dư", sm.trim), ("Loại khỏi danh sách", sm.drop),
            ("Kiểm tra tay (chờ kiểm tra lại)", sm.manual), ("Cần bù", sm.shortage_total), ("Dư", sm.surplus_total)]
    ws.write(3, 0, "Chỉ số", book.f_h)
    ws.write(3, 1, "Số link", book.f_h)
    for i, (k, v) in enumerate(kpis, start=4):
        ws.write(i, 0, k, book.f_k)
        ws.write_number(i, 1, v, book.f_v)
    r = 4 + len(kpis) + 1
    ws.write(r, 0, "Kết luận", book.f_sec)
    for i, t in enumerate(conclusions(sm, stats), start=r + 1):
        ws.merge_range(i, 0, i, 2, "• " + t, book.f_note)

    ws = book.wb.add_worksheet("Chi tiết từng link")
    _write_table(book, ws, 0, LINK_COLUMNS, [link_fields(c) for c in checks])

    ws = book.wb.add_worksheet("Theo kế hoạch")
    _write_table(book, ws, 0, PLAN_COLUMNS, [plan_fields(s) for s in stats], freeze_cols=3)

    _partner_sheets(book, checks, stats, cfg, titled=False)
    book.close()
    return path


SHEET_REMOVE = "1. Báo yêu cầu gỡ"
SHEET_TOPUP = "2. Textlink cần bù"


def _partner_sheets(book: _Book, checks: list[LinkCheck], stats: list[PlanStat], cfg: Config,
                    titled: bool = True) -> None:
    top = 3 if titled else 0
    rem = removal_fields(removal_requests(checks))
    ws = book.wb.add_worksheet(SHEET_REMOVE)
    if titled:
        ws.write(0, 0, f"Danh sách báo yêu cầu gỡ – {cfg.target_domain}", book.f_title)
        ws.write(1, 0, f"Ngày rà soát: {datetime.now():%d/%m/%Y} · GỠ: gỡ link khỏi bài · "
                       "LOẠI KHỎI DANH SÁCH: bài lỗi / không có link, không tính vào số link đã đi", book.f_sub)
    _write_table(book, ws, top, REMOVE_COLUMNS, rem, freeze_cols=3)
    top_rows = topup_fields(topup_requests(stats))
    ws = book.wb.add_worksheet(SHEET_TOPUP)
    if titled:
        ws.write(0, 0, f"Danh sách textlink cần bù (triển khai gói mới) – {cfg.target_domain}", book.f_title)
        ws.write(1, 0, f"Ngày rà soát: {datetime.now():%d/%m/%Y} · Cùng định dạng file kế hoạch", book.f_sub)
    _write_table(book, ws, top, topup_columns(sum(r["qty"] for r in top_rows)), top_rows, freeze_cols=3)


def write_partner_excel(path: str | Path, checks: list[LinkCheck], stats: list[PlanStat],
                        cfg: Config) -> Path:
    """File gui doi tac: 2 sheet – bao yeu cau go, textlink can bu."""
    path = Path(path)
    book = _Book(path)
    _partner_sheets(book, checks, stats, cfg)
    book.close()
    return path
