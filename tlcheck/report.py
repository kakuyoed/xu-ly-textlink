# -*- coding: utf-8 -*-
"""Xuat bao cao: file Excel nhieu sheet + ban nhap noi dung gui doi tac (Markdown)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import xlsxwriter

from .analyzer import LinkCheck, SEV_FIX, SEV_INFO, SEV_MISSING, SEV_REMOVE, SEV_WARN
from .config import Config
from .fetcher import FetchResult
from .loader import PlanRow
from .reconcile import (ACT_CONFIRM, ACT_DROP, ACT_DUP, ACT_FIX, ACT_KEEP, ACT_MANUAL, ACT_READD,
                        ACT_REMOVE, ACT_REMOVE_REPLACE, ACT_TRIM, PlanStat, Summary)
from .textnorm import url_key

ACTION_COLORS = {
    ACT_KEEP: ("#E3F4E1", "#1E6B2B"),
    ACT_FIX: ("#FFF3CD", "#7A5B00"),
    ACT_REMOVE: ("#F8D7DA", "#8A1C25"),
    ACT_REMOVE_REPLACE: ("#F5C2C7", "#7A121C"),
    ACT_READD: ("#FFE0C2", "#8A4300"),
    ACT_DROP: ("#FFE0C2", "#8A4300"),
    ACT_TRIM: ("#E6DDF5", "#4A2A85"),
    ACT_CONFIRM: ("#DCEBFA", "#17497A"),
    ACT_DUP: ("#E9ECEF", "#444C55"),
    ACT_MANUAL: ("#DCEBFA", "#17497A"),
}
ACTION_ORDER = [ACT_REMOVE_REPLACE, ACT_REMOVE, ACT_READD, ACT_DROP, ACT_FIX, ACT_TRIM,
                ACT_CONFIRM, ACT_MANUAL, ACT_DUP, ACT_KEEP]

ISSUE_LABELS = {
    "HTTP_DEAD": "Không truy cập được bài báo",
    "HTTP_UNREACHABLE": "Không kết nối được – cần mở tay",
    "HTTP_404": "Bài báo 404/410",
    "HTTP_5XX": "Máy chủ báo lỗi 5xx",
    "HTTP_OTHER": "Mã HTTP bất thường",
    "HTTP_BLOCKED": "Trang chặn công cụ (401/403)",
    "REDIRECTED": "Bài bị chuyển hướng, không còn link",
    "REDIRECT_MOVED": "Bài đổi URL (link vẫn còn)",
    "REDIRECT_CHAIN": "Chuỗi chuyển hướng dài",
    "SOFT_404": "Soft 404",
    "META_REFRESH": "Có meta refresh",
    "NO_LINK": "Không có link về domain đích",
    "NO_LINK_JS": "Nghi link chèn bằng JS – cần kiểm tra tay",
    "NOINDEX": "Trang bị chặn index",
    "NOT_INDEXED": "Trang chưa được index",
    "CANONICAL": "Canonical trỏ URL khác",
    "TOPIC_TOXIC": "Chủ đề độc hại",
    "TOPIC_OFF": "Sai chủ đề",
    "TOPIC_PART": "Chủ đề liên quan một phần",
    "TOPIC_UNKNOWN": "Không đánh giá được chủ đề",
    "MANY_OUTBOUND": "Bài có quá nhiều link ra ngoài",
    "HIDDEN": "Link ẩn",
    "OFF_PLAN": "Link ngoài kế hoạch",
    "WRONG_TARGET": "Sai URL đích",
    "VIA_REDIRECT": "Link qua trang trung gian",
    "DEST_BROKEN": "Trang đích lỗi khi bấm vào",
    "DEST_REDIRECT": "Trang đích tự chuyển hướng",
    "WRONG_ANCHOR": "Sai anchor",
    "ANCHOR_PARTIAL": "Anchor lệch nhẹ",
    "REPORT_MISMATCH": "Anchor báo cáo khác thực tế",
    "NOFOLLOW": "Nofollow (kế hoạch dofollow)",
    "CONTEXT_OFF": "Ngữ cảnh trước/sau lệch kịch bản",
    "UNNATURAL": "Anchor chưa tự nhiên",
    "PLACE_FOOTER": "Đặt ở footer",
    "PLACE_HEADER": "Đặt ở header/menu",
    "REPLICATED": "Link nhân bản nhiều trang",
    "LINK_BLOCK": "Nằm trong khối bán textlink",
    "OTHER_LINKS": "Trang có thêm link khác về site",
    "DUPLICATE": "Dòng trùng lặp",
}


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
                    if up.startswith(("THIẾU", "SAI", "404", "KHÔNG", "LỖI", "BỊ CHẶN", "CHƯA INDEX")):
                        fmt = self.f_bad
                    elif up.startswith(("ĐỦ", "ĐÚNG", "200", "CÓ", "ĐÃ INDEX", "KHỚP CHÍNH XÁC", "KHỚP CHỦ ĐỀ")):
                        fmt = self.f_good
                    elif up.startswith(("DƯ", "KHỚP MỘT PHẦN", "LIÊN QUAN", "CHƯA KIỂM TRA", "LỆCH", "CHỜ")):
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
def _http_text(fr: FetchResult | None) -> str:
    if fr is None:
        return "Lỗi"
    if fr.status == 0:
        return f"Lỗi: {fr.error}"
    if fr.redirected_elsewhere and fr.chain:
        return f"{fr.chain[0][0]} → {fr.status}"
    return str(fr.status)


def _detail_rows(checks: list[LinkCheck]) -> tuple[list[tuple[str, int]], list[str], list[list]]:
    headers = [
        ("STT", 6), ("Link báo đối tác gửi", 52), ("ĐỀ XUẤT", 16), ("Việc cần làm", 60),
        ("Điểm CL", 8), ("Hạng", 6),
        ("Đầu báo", 24), ("Phân hạng báo", 24), ("Mã HTTP", 12), ("Chuỗi redirect", 14),
        ("URL cuối (nếu bị chuyển hướng)", 40), ("Index", 14), ("Căn cứ index", 34),
        ("Bấm để kiểm tra index", 30),
        ("Có link về site?", 12), ("Anchor đối tác báo", 30), ("Anchor thực tế trên trang", 30),
        ("Từ khóa theo kế hoạch", 30), ("Kết quả anchor", 16), ("% giống", 8),
        ("URL đích thực tế", 44), ("URL đích theo kế hoạch", 44), ("Đúng URL đích?", 12),
        ("Bấm thử link đích", 34), ("Rel", 14), ("Vị trí đặt link", 24), ("Khối HTML chứa link", 36),
        ("Mô tả trước (thực tế)", 36), ("Mô tả sau (thực tế)", 36), ("Ngữ cảnh so kịch bản", 18),
        ("Độ tự nhiên", 36), ("Phạm vi lặp", 22), ("Căn cứ phạm vi lặp", 36),
        ("Tiêu đề bài báo", 46), ("Chuyên mục", 20), ("Điểm chủ đề", 9), ("Nhận định chủ đề", 18),
        ("Căn cứ chủ đề", 44), ("Link ngoài trong thân bài", 10), ("Vấn đề phát hiện", 70),
    ]
    kinds = ["num", "url", "action", "text", "num", "num",
             "text", "text", "state", "text", "url", "state", "text", "url",
             "state", "text", "text", "text", "state", "num",
             "url", "url", "state", "text", "text", "text", "text",
             "text", "text", "state", "text", "text", "text",
             "text", "text", "num", "state", "text", "num", "text"]
    rows: list[list] = []
    for c in checks:
        fr, pg, lk, pl = c.fetch, c.page, c.link, c.plan
        final = fr.final_url if (fr and fr.redirected_elsewhere) else ""
        rel = ""
        if lk is not None:
            rel = "nofollow" if lk.nofollow else "dofollow"
            if lk.rel:
                rel += f" (rel=\"{lk.rel}\")"
        target_ok = "" if c.target_ok is None else ("Đúng" if c.target_ok else "Sai")
        rows.append([
            c.row.stt or c.row.source_row, c.row.article_url, c.action, c.action_detail,
            c.quality if lk is not None else "", c.grade,
            c.domain, c.tier_label, _http_text(fr), fr.chain_text if fr else "", final,
            c.index.status, c.index.detail, c.index.query_url,
            "Có" if lk is not None else "Không",
            c.row.anchor_hint, lk.anchor if lk else "", pl.keyword if pl else "",
            c.anchor_status, round(c.anchor_sim * 100) if lk is not None and pl is not None else "",
            lk.target_url if lk else "", pl.target_url if pl else "", target_ok,
            c.dest_note, rel, lk.placement if lk else "", lk.placement_path if lk else "",
            lk.context_before if lk else "", lk.context_after if lk else "", c.context_status,
            c.natural, c.scope.label if lk else "", c.scope.detail if lk else "",
            pg.title if pg else "", pg.category if pg else "",
            c.topic.score if pg else "", c.topic.label if pg else "", c.topic.explain if pg else "",
            pg.outbound_in_content if pg else "", c.issue_text,
        ])
    return headers, kinds, rows


def _conclusions(sm: Summary, stats: list[PlanStat]) -> list[str]:
    out: list[str] = []
    diff = sm.valid - sm.plan_total
    n_over = sum(1 for s in stats if s.surplus)
    out.append(f"Link hợp lệ: {sm.valid}/{sm.plan_total} theo kế hoạch ({diff:+d}). Tính theo từng dòng kế hoạch: "
               f"thiếu {sm.shortage_total} link ở {sm.rows_short} dòng, dư {sm.surplus_total} link ở {n_over} dòng.")
    if sm.shortage_total:
        out.append(f"{sm.rows_short} dòng kế hoạch bị thiếu, cần đối tác BÙ tổng cộng {sm.shortage_total} link.")
    if sm.remove:
        out.append(f"{sm.remove} link phải GỠ (404, không index, sai chủ đề, link ẩn…).")
    if sm.readd:
        out.append(f"{sm.readd} bài đối tác báo đã đi nhưng thực tế KHÔNG có link.")
    if sm.fix:
        out.append(f"{sm.fix} link cần SỬA (sai anchor, sai URL đích, nofollow…).")
    if sm.trim:
        out.append(f"{sm.trim} link dư vượt ngưỡng +{sm.tolerance}/dòng, đề nghị BỎ BỚT (đã chọn link điểm thấp nhất).")
    if sm.off_plan:
        out.append(f"{sm.off_plan} dòng không khớp được với dòng kế hoạch nào – cần xác nhận lại.")
    if sm.duplicates:
        out.append(f"{sm.duplicates} dòng trùng lặp trong danh sách đối tác gửi.")
    if sm.index_unknown:
        out.append(f"{sm.index_unknown} bài CHƯA kiểm tra được index tự động – xem cột 'Bấm để kiểm tra index'.")
    if sm.manual:
        out.append(f"{sm.manual} bài cần mở tay kiểm tra (trang chặn công cụ hoặc nghi link chèn bằng JavaScript).")
    if len(out) == 1 and diff == 0:
        out.append("Không phát hiện vấn đề cần xử lý.")
    return out


def write_excel(path: str | Path, checks: list[LinkCheck], stats: list[PlanStat], sm: Summary,
                cfg: Config, targets: dict[str, FetchResult] | None = None,
                meta: dict[str, str] | None = None) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bk = _Book(path)
    wb = bk.wb
    meta = meta or {}

    # ============================================================ Tong quan
    ws = wb.add_worksheet("Tổng quan")
    ws.hide_gridlines(2)
    ws.set_column(0, 0, 46)
    ws.set_column(1, 1, 16)
    ws.set_column(2, 2, 4)
    ws.set_column(3, 3, 46)
    ws.set_column(4, 4, 16)
    ws.write(0, 0, f"BÁO CÁO RÀ SOÁT TEXTLINK BÁO – {cfg.target_domain}", bk.f_title)
    ws.write(1, 0, f"Lập lúc {datetime.now():%d/%m/%Y %H:%M}  |  Kế hoạch: {meta.get('plan', '')}  |  "
                   f"Danh sách đối tác: {meta.get('deployed', '')}", bk.f_sub)

    r = 3
    ws.write(r, 0, "KẾT LUẬN NHANH", bk.f_sec)
    ws.write(r, 1, "", bk.f_sec)
    for line in _conclusions(sm, stats):
        r += 1
        ws.merge_range(r, 0, r, 4, "•  " + line, bk.f_note)
        if len(line) > 105:
            ws.set_row(r, 28)
    r += 2

    left = [
        ("Số link theo kế hoạch", sm.plan_total),
        ("Số dòng kế hoạch (anchor × URL đích)", sm.plan_rows),
        ("Số link đối tác báo đã đi", sm.reported),
        ("Số bài báo (URL không trùng)", sm.unique_articles),
        ("Bài báo trả mã 200", sm.http_ok),
        ("Bài có link về site", sm.link_found),
        ("Link HỢP LỆ tính vào kế hoạch", sm.valid),
        ("Chênh lệch so với kế hoạch", sm.valid - sm.plan_total),
    ]
    right = [
        ("GIỮ nguyên", sm.keep),
        ("Cần SỬA", sm.fix),
        ("Cần GỠ / GỠ & BÙ", sm.remove),
        ("Báo có nhưng KHÔNG có link", sm.readd),
        ("Dư – đề nghị BỎ BỚT", sm.trim),
        ("Tổng số link cần BÙ", sm.shortage_total),
        ("Ngoài kế hoạch", sm.off_plan),
        ("Cần kiểm tra tay", sm.manual),
    ]
    ws.write(r, 0, "SỐ LƯỢNG", bk.f_sec)
    ws.write(r, 1, "", bk.f_sec)
    ws.write(r, 3, "HÀNH ĐỘNG ĐỀ XUẤT", bk.f_sec)
    ws.write(r, 4, "", bk.f_sec)
    for i, ((k1, v1), (k2, v2)) in enumerate(zip(left, right), start=r + 1):
        ws.write(i, 0, k1, bk.f_k)
        ws.write(i, 1, v1, bk.f_v)
        ws.write(i, 3, k2, bk.f_k)
        ws.write(i, 4, v2, bk.f_v)
    r += len(left) + 2

    def breakdown(row: int, col: int, title: str, counter: Counter, order: list[str] | None = None) -> int:
        ws.write(row, col, title, bk.f_sec)
        ws.write(row, col + 1, "", bk.f_sec)
        keys = [k for k in (order or []) if k in counter] + \
               [k for k, _ in counter.most_common() if k not in (order or [])]
        for j, k in enumerate(keys, start=row + 1):
            ws.write(j, col, k, bk.f_k)
            ws.write(j, col + 1, counter[k], bk.f_v)
        return row + len(keys) + 2

    with_link = [c for c in checks if c.link is not None]
    r1 = breakdown(r, 0, "VỊ TRÍ ĐẶT LINK", Counter(c.link.placement for c in with_link))
    r2 = breakdown(r, 3, "PHÂN HẠNG ĐẦU BÁO", Counter(c.tier_label for c in checks))
    r = max(r1, r2)
    r1 = breakdown(r, 0, "CHỦ ĐỀ BÀI BÁO", Counter(c.topic.label for c in checks if c.page is not None))
    r2 = breakdown(r, 3, "TRẠNG THÁI INDEX", Counter(c.index.status for c in checks))
    r = max(r1, r2)
    r1 = breakdown(r, 0, "MÃ HTTP BÀI BÁO", Counter(_http_text(c.fetch).split(":")[0] for c in checks))
    r2 = breakdown(r, 3, "HẠNG CHẤT LƯỢNG LINK", Counter(c.grade for c in with_link), ["A", "B", "C", "D"])
    r = max(r1, r2)

    issue_counter: Counter = Counter()
    for c in checks:
        for i in c.issues:
            if i.severity != SEV_INFO:
                issue_counter[f"[{i.severity}] {ISSUE_LABELS.get(i.code, i.code)}"] += 1
    sev_rank = {SEV_REMOVE: 0, SEV_MISSING: 1, SEV_FIX: 2, SEV_WARN: 3}
    ordered = sorted(issue_counter, key=lambda k: (sev_rank.get(k[1:k.index("]")], 9), -issue_counter[k]))
    breakdown(r, 0, "VẤN ĐỀ PHÁT HIỆN (số link)", issue_counter, ordered)

    # ======================================================= Chi tiet link
    ws = wb.add_worksheet("Chi tiết link")
    headers, kinds, rows = _detail_rows(checks)
    bk.table(ws, 0, headers, rows, kinds, row_height=62)
    ws.freeze_panes(1, 3)

    # ================================================== Doi chieu ke hoach
    ws = wb.add_worksheet("Đối chiếu kế hoạch")
    headers = [("STT KH", 7), ("Mô tả trước", 22), ("Từ khóa (anchor)", 34), ("Mô tả sau", 20),
               ("Dofollow", 9), ("URL đích", 52), ("Kế hoạch", 9), ("Đối tác báo", 9),
               ("Tìm thấy link", 9), ("Hợp lệ", 8), ("Phải gỡ", 8), ("Chưa gắn link", 9),
               ("Cần sửa", 8), ("Thiếu", 7), ("Dư", 6), ("Kết luận", 22),
               ("Yêu cầu đối tác", 34), ("Các bài báo đã đi (STT)", 30)]
    kinds = ["num", "text", "text", "text", "num", "url", "num", "num", "num", "num", "num",
             "num", "num", "num", "num", "state", "text", "text"]
    rows = []
    for st in stats:
        p = st.plan
        rows.append([p.stt, p.desc_before, p.keyword, p.desc_after, 1 if p.dofollow else 0,
                     p.target_url, p.qty, st.reported, st.found, st.valid, st.to_remove,
                     st.not_placed, st.need_fix, st.shortage, st.surplus, st.status, st.request,
                     ", ".join(str(c.row.stt or c.row.source_row) for c in st.checks)])
    rows.append(["", "", "TỔNG", "", "", "", sm.plan_total, sum(s.reported for s in stats),
                 sum(s.found for s in stats), sum(s.valid for s in stats),
                 sum(s.to_remove for s in stats), sum(s.not_placed for s in stats),
                 sum(s.need_fix for s in stats), sm.shortage_total, sm.surplus_total, "", "", ""])
    bk.table(ws, 0, headers, rows, kinds)
    ws.freeze_panes(1, 3)

    # ================================================== Theo URL dich
    ws = wb.add_worksheet("Theo URL đích")
    agg: dict[str, dict] = {}
    for st in stats:
        a = agg.setdefault(st.plan.target_key, {"url": st.plan.target_url, "rows": 0, "plan": 0,
                                                "valid": 0, "remove": 0, "short": 0, "over": 0,
                                                "trim": 0})
        a["rows"] += 1
        a["plan"] += st.plan.qty
        a["valid"] += st.valid
        a["remove"] += st.to_remove
        a["short"] += st.shortage
        a["over"] += st.surplus
        a["trim"] += st.trim
    headers = [("URL đích", 60), ("Mã HTTP trang đích", 14), ("Ghi chú trang đích", 40),
               ("Số anchor", 9), ("Kế hoạch", 9), ("Hợp lệ", 8), ("Phải gỡ", 8), ("Thiếu", 7),
               ("Dư", 6), ("Kết luận", 20)]
    kinds = ["url", "state", "text", "num", "num", "num", "num", "num", "num", "state"]
    rows = []
    for key, a in agg.items():
        tr = (targets or {}).get(key)
        code, note = "", ""
        if tr is not None:
            code = _http_text(tr)
            if tr.status == 200 and tr.redirected_elsewhere:
                note = f"Chuyển hướng sang {tr.final_url}"
            elif tr.status == 200:
                note = "Trang đích hoạt động bình thường"
            else:
                note = "Trang đích lỗi – cần xử lý phía website mình trước khi nghiệm thu"
        verdict = f"THIẾU {a['short']}" if a["short"] else (
            f"DƯ {a['over']}" if a["over"] else "ĐỦ")
        rows.append([a["url"], code, note, a["rows"], a["plan"], a["valid"], a["remove"],
                     a["short"], a["over"], verdict])
    bk.table(ws, 0, headers, rows, kinds, freeze=False)
    ws.freeze_panes(1, 1)

    # ================================================== Yeu cau doi tac
    ws = wb.add_worksheet("Yêu cầu đối tác")
    headers = [("Loại yêu cầu", 18), ("STT", 6), ("Link báo", 54), ("Anchor", 32),
               ("URL đích", 46), ("Việc cần làm / lý do", 80)]
    kinds = ["action", "num", "url", "text", "url", "text"]
    rows = []
    rank = {a: i for i, a in enumerate(ACTION_ORDER)}
    for c in sorted((c for c in checks if c.action and c.action != ACT_KEEP),
                    key=lambda x: rank.get(x.action, 99)):
        anchor = c.plan.keyword if c.plan else (c.link.anchor if c.link else c.row.anchor_hint)
        target = c.plan.target_url if c.plan else (c.link.target_url if c.link else "")
        rows.append([c.action, c.row.stt or c.row.source_row, c.row.article_url, anchor, target,
                     c.action_detail])
    for st in stats:
        if st.extra_new:
            rows.append(["BÙ MỚI", "", "", st.plan.keyword, st.plan.target_url,
                         f"Bù thêm {st.extra_new} textlink mới (kế hoạch {st.plan.qty}, hợp lệ {st.valid}). "
                         f"Kịch bản: {st.plan.full_sentence}"])
    bk.table(ws, 0, headers, rows, kinds, freeze=False)
    ws.freeze_panes(1, 1)

    # ================================================== Theo dau bao
    ws = wb.add_worksheet("Theo đầu báo")
    dom: dict[str, list[LinkCheck]] = defaultdict(list)
    for c in checks:
        dom[c.domain].append(c)
    headers = [("Đầu báo", 30), ("Phân hạng", 30), ("Số link báo", 9), ("Có link", 8),
               ("Giữ", 6), ("Sửa", 6), ("Gỡ", 6), ("Không có link", 9), ("Bỏ bớt", 7),
               ("Điểm CL trung bình", 10), ("Điểm chủ đề TB", 10), ("Vị trí phổ biến", 26),
               ("Nhận xét", 50)]
    kinds = ["text", "text", "num", "num", "num", "num", "num", "num", "num", "num", "num",
             "text", "text"]
    rows = []
    for d, lst in sorted(dom.items(), key=lambda kv: -len(kv[1])):
        linked = [c for c in lst if c.link is not None]
        q = round(sum(c.quality for c in linked) / len(linked)) if linked else ""
        paged = [c for c in lst if c.page is not None]
        t = round(sum(c.topic.score for c in paged) / len(paged)) if paged else ""
        place = Counter(c.link.placement for c in linked).most_common(1)
        n_rm = sum(1 for c in lst if c.action in (ACT_REMOVE, ACT_REMOVE_REPLACE))
        remark = []
        if linked and isinstance(q, int):
            remark.append("Nên ưu tiên giữ" if q >= 70 else "Chất lượng trung bình" if q >= 50
                          else "Chất lượng thấp – cân nhắc không dùng lại")
        if n_rm and n_rm == len(lst):
            remark.append("toàn bộ link trên đầu báo này phải gỡ")
        if any(c.has("REPLICATED") for c in lst):
            remark.append("link bị nhân bản nhiều trang")
        if any(c.has("MANY_OUTBOUND", "LINK_BLOCK") for c in lst):
            remark.append("có dấu hiệu bán link đại trà")
        rows.append([d, lst[0].tier_label, len(lst), len(linked),
                     sum(1 for c in lst if c.action == ACT_KEEP),
                     sum(1 for c in lst if c.action == ACT_FIX), n_rm,
                     sum(1 for c in lst if c.action in (ACT_READD, ACT_DROP)),
                     sum(1 for c in lst if c.action == ACT_TRIM), q, t,
                     place[0][0] if place else "", "; ".join(remark)])
    bk.table(ws, 0, headers, rows, kinds, freeze=False)
    ws.freeze_panes(1, 1)

    # ================================================== Huong dan doc
    ws = wb.add_worksheet("Cách đọc báo cáo")
    ws.hide_gridlines(2)
    ws.set_column(0, 0, 26)
    ws.set_column(1, 1, 110)
    ws.write(0, 0, "CÁCH ĐỌC BÁO CÁO", bk.f_title)
    guide = [
        ("ĐỀ XUẤT", ""),
        (ACT_KEEP, "Link đạt: đúng bài, đúng anchor, đúng URL đích, không có lỗi phải xử lý."),
        (ACT_FIX, "Giữ bài báo, yêu cầu đối tác sửa lại link (sai anchor, sai URL đích, nofollow, link qua trung gian…)."),
        (ACT_REMOVE, "Link có lỗi nặng (404, không index, sai chủ đề, link ẩn…) và sau khi gỡ số lượng vẫn đủ kế hoạch."),
        (ACT_REMOVE_REPLACE, "Link có lỗi nặng và gỡ đi thì thiếu số lượng → gỡ và bù 1 textlink mới."),
        (ACT_READD, "Đối tác báo đã đi nhưng trên trang không có link → gắn lại trên bài đó hoặc bù bài khác."),
        (ACT_DROP, "Bài không có link nhưng số lượng đã đủ → chỉ cần loại khỏi danh sách nghiệm thu."),
        (ACT_TRIM, f"Dòng kế hoạch dư hơn {sm.tolerance} link → đề nghị bỏ các link điểm chất lượng thấp nhất."),
        (ACT_CONFIRM, "Link có thật nhưng anchor/URL đích không nằm trong kế hoạch."),
        (ACT_MANUAL, "Trang chặn công cụ tự động (401/403) → cần mở trình duyệt để kiểm tra."),
        ("", ""),
        ("ĐIỂM CHẤT LƯỢNG (0–100)", ""),
        ("Uy tín đầu báo", "Tối đa 30 điểm: Tier 1 = 30, Tier 2 = 22, Tier 3/chưa phân loại = 10 (sửa danh sách trong config.yaml)."),
        ("Liên quan chủ đề", "Tối đa 30 điểm: bằng 30% điểm chủ đề của bài báo."),
        ("Vị trí đặt link", "Tối đa 20 điểm: chèn trong câu = 20, dòng riêng trong bài = 15, khối trong bài = 12, "
                            "khối chuyên mục = 10, sidebar = 9, khối quảng cáo = 8, header = 6, footer = 4."),
        ("Index", "10 điểm nếu đã index, 6 nếu chưa kiểm tra, 0 nếu chưa index/bị chặn."),
        ("Dofollow + anchor", "5 điểm dofollow; 5 điểm anchor khớp chính xác (3 nếu khớp một phần)."),
        ("Điểm trừ", "Bài nhiều link ra ngoài −8; link nhân bản nhiều trang −6 đến −8; canonical lệch −5; "
                     "khối bán textlink −3; anchor chưa tự nhiên −3. Link có lỗi phải gỡ: tối đa 30 điểm."),
        ("Hạng", "A ≥ 75 | B ≥ 60 | C ≥ 45 | D < 45."),
        ("", ""),
        ("GIỚI HẠN CẦN BIẾT", ""),
        ("Index", "Chỉ kết luận 'Đã index'/'Chưa index' khi có API tìm kiếm hoặc file bạn nhập tay. Không có thì công cụ "
                  "chỉ phát hiện được trang bị CHẶN index (noindex, robots.txt) và để sẵn link site: cho bạn bấm."),
        ("Phạm vi lặp", "Ước lượng từ vài trang mẫu cùng site (trang chủ, chuyên mục, vài bài khác), không phải đếm chính xác số trang."),
        ("Uy tín đầu báo", "Dựa trên danh sách phân hạng trong config.yaml do bạn quản lý, công cụ không tự đo được độ uy tín."),
        ("Chủ đề", "Chấm theo từ khóa chủ đề trong config.yaml xuất hiện ở tiêu đề, mô tả, chuyên mục, thân bài. "
                   "Bài điểm sát ngưỡng nên xem lại bằng mắt."),
        ("Link chèn bằng JavaScript", "Mặc định công cụ đọc HTML gốc. Link do JS chèn sẽ báo 'nghi chèn bằng JS' – chạy lại với --render."),
    ]
    for i, (k, v) in enumerate(guide, start=2):
        if k and not v:
            ws.write(i, 0, k, bk.f_sec)
            ws.write(i, 1, "", bk.f_sec)
        elif k in bk.f_act:
            ws.write(i, 0, k, bk.f_act[k])
            ws.write(i, 1, v, bk.f_cell)
        elif k:
            ws.write(i, 0, k, bk.f_k)
            ws.write(i, 1, v, bk.f_cell)

    bk.close()
    return path


# --------------------------------------------------------------------------- #
def write_partner_note(path: str | Path, checks: list[LinkCheck], stats: list[PlanStat],
                       sm: Summary, cfg: Config) -> Path:
    """Ban nhap noi dung gui doi tac (Markdown, dan vao email/Zalo duoc)."""
    path = Path(path)
    L: list[str] = []
    L.append(f"# Kết quả nghiệm thu textlink báo – {cfg.target_domain}")
    L.append("")
    L.append(f"Ngày rà soát: {datetime.now():%d/%m/%Y}")
    L.append("")
    L.append(f"- Kế hoạch: **{sm.plan_total}** link | Đã báo: **{sm.reported}** link | "
             f"Hợp lệ: **{sm.valid}** link")
    L.append(f"- Cần gỡ: **{sm.remove}** | Cần sửa: **{sm.fix}** | Báo có nhưng không có link: "
             f"**{sm.readd}** | Cần bù: **{sm.shortage_total}** | Đề nghị bỏ bớt: **{sm.trim}**")
    L.append("")

    counter = [0]

    def section(title: str, actions: tuple[str, ...], intro: str) -> None:
        items = [c for c in checks if c.action in actions]
        if not items:
            return
        counter[0] += 1
        L.append(f"## {counter[0]}. {title} ({len(items)})")
        L.append("")
        L.append(intro)
        L.append("")
        for n, c in enumerate(items, 1):
            anchor = c.plan.keyword if c.plan else (c.link.anchor if c.link else c.row.anchor_hint)
            target = c.plan.target_url if c.plan else (c.link.target_url if c.link else "")
            L.append(f"{n}. {c.row.article_url}")
            if anchor or target:
                L.append(f"   - Anchor: \"{anchor}\" → {target}")
            if c.action_detail:
                L.append(f"   - {c.action_detail}")
        L.append("")

    section("Link cần gỡ và bù link mới", (ACT_REMOVE_REPLACE,),
            "Các link dưới đây có lỗi, gỡ đi thì thiếu số lượng theo kế hoạch nên cần bù link mới:")
    section("Link cần gỡ", (ACT_REMOVE,),
            "Các link dưới đây có lỗi cần gỡ (phần cần bù, nếu có, đã tính ở mục trên và bảng tổng hợp cuối):")
    section("Bài chưa gắn link", (ACT_READD,),
            "Danh sách báo đã đi nhưng trên trang không có link về website. Đề nghị gắn lại hoặc bù bài khác:")
    section("Link cần sửa", (ACT_FIX,),
            "Giữ nguyên bài, đề nghị chỉnh lại link theo đúng kế hoạch:")
    section("Link dư đề nghị bỏ", (ACT_TRIM,),
            f"Số lượng vượt kế hoạch hơn {sm.tolerance} link/anchor. Đề nghị bỏ các link sau (chất lượng thấp nhất trong nhóm):")
    section("Link ngoài kế hoạch cần xác nhận", (ACT_CONFIRM,),
            "Các link sau không khớp với anchor/URL đích nào trong kế hoạch:")
    section("Bài không có link – loại khỏi danh sách nghiệm thu", (ACT_DROP,),
            "Số lượng đã đủ nên không cần bù, chỉ không tính các bài này:")

    short = [s for s in stats if s.shortage]
    if short:
        counter[0] += 1
        L.append(f"## {counter[0]}. Tổng hợp số lượng cần bù theo anchor ({sm.shortage_total} link)")
        L.append("")
        L.append("| Mô tả trước | Anchor (gắn link) | Mô tả sau | URL đích | Kế hoạch | Hợp lệ | Cần bù |")
        L.append("|---|---|---|---|---:|---:|---:|")
        for s in short:
            L.append(f"| {s.plan.desc_before} | {s.plan.keyword} | {s.plan.desc_after} | {s.plan.target_url} "
                     f"| {s.plan.qty} | {s.valid} | {s.shortage} |")
        L.append("")
    path.write_text("\n".join(L), encoding="utf-8")
    return path
