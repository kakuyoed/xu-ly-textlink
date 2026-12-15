# -*- coding: utf-8 -*-
"""Cham diem chat luong, doi chieu so luong voi ke hoach va ra de xuat cho tung link."""
from __future__ import annotations

from dataclasses import dataclass, field

from .analyzer import (AN_EXACT, AN_PARTIAL, LinkCheck, SEV_FIX, SEV_MISSING, SEV_REMOVE)
from .config import Config
from .extractor import (PL_ADS, PL_BOX, PL_FOOTER, PL_HEADER, PL_IN_BOX, PL_IN_LINE, PL_IN_TEXT,
                        PL_OTHER, PL_SIDEBAR)
from .indexing import IDX_UNKNOWN, IDX_YES
from .loader import PlanRow
from .scope import SC_SITEWIDE

ACT_KEEP = "GIỮ"
ACT_FIX = "SỬA"
ACT_REMOVE = "GỠ"
ACT_REMOVE_REPLACE = "GỠ & BÙ"
ACT_READD = "GẮN LẠI / BÙ"
ACT_DROP = "LOẠI KHỎI DANH SÁCH"
ACT_TRIM = "BỎ BỚT (dư)"
ACT_CONFIRM = "XÁC NHẬN LẠI"
ACT_DUP = "BỎ DÒNG TRÙNG"
ACT_MANUAL = "KIỂM TRA TAY"

_PLACE_PTS = {PL_IN_TEXT: 20, PL_IN_LINE: 15, PL_IN_BOX: 12, PL_BOX: 10, PL_SIDEBAR: 9,
              PL_ADS: 8, PL_OTHER: 7, PL_HEADER: 6, PL_FOOTER: 4}


def score_quality(c: LinkCheck) -> tuple[int, str]:
    """Diem chat luong 0-100 cua mot textlink va hang A/B/C/D."""
    if c.link is None or c.fetch is None or c.fetch.status != 200:
        return 0, "—"
    s = {1: 30, 2: 22}.get(c.tier, 10)                       # uy tin dau bao     (toi da 30)
    s += c.topic.score * 0.30                                 # lien quan chu de   (toi da 30)
    s += _PLACE_PTS.get(c.link.placement, 7)                  # vi tri dat link    (toi da 20)
    s += 10 if c.index.status == IDX_YES else (6 if c.index.status == IDX_UNKNOWN else 0)
    s += 0 if c.link.nofollow else 5                          # dofollow
    s += 5 if c.anchor_status == AN_EXACT else (3 if c.anchor_status == AN_PARTIAL else 0)

    if c.has("MANY_OUTBOUND"):
        s -= 8
    if c.has("REPLICATED"):
        s -= 8 if c.scope.label == SC_SITEWIDE else 6
    if c.has("CANONICAL"):
        s -= 5
    if c.has("LINK_BLOCK"):
        s -= 3
    if c.has("UNNATURAL"):
        s -= 3
    if c.must_remove:
        s = min(s, 30)          # link co loi phai go: khong the xep hang cao
    if c.has("HIDDEN", "TOPIC_TOXIC"):
        s = min(s, 5)
    score = int(max(0, min(100, round(s))))
    grade = "A" if score >= 75 else "B" if score >= 60 else "C" if score >= 45 else "D"
    return score, grade


@dataclass
class PlanStat:
    plan: PlanRow
    checks: list[LinkCheck] = field(default_factory=list)
    reported: int = 0
    found: int = 0
    valid: int = 0
    need_fix: int = 0
    to_remove: int = 0
    not_placed: int = 0
    unverified: int = 0
    shortage: int = 0
    surplus: int = 0
    trim: int = 0
    extra_new: int = 0          # so link moi can bu them (ngoai cac link go/gan lai)
    status: str = ""
    request: str = ""


@dataclass
class Summary:
    plan_total: int = 0
    plan_rows: int = 0
    reported: int = 0
    unique_articles: int = 0
    http_ok: int = 0
    link_found: int = 0
    valid: int = 0
    keep: int = 0
    fix: int = 0
    remove: int = 0
    readd: int = 0
    trim: int = 0
    manual: int = 0
    off_plan: int = 0
    duplicates: int = 0
    shortage_total: int = 0
    surplus_total: int = 0
    rows_short: int = 0
    rows_over: int = 0
    rows_ok: int = 0
    indexed: int = 0
    index_unknown: int = 0
    index_bad: int = 0
    tolerance: int = 3


def _fix_text(c: LinkCheck) -> str:
    """Tom tat viec can lam cho 1 link (dua doi tac)."""
    order = {SEV_REMOVE: 0, SEV_MISSING: 1, SEV_FIX: 2}
    items = sorted((i for i in c.issues if i.severity in order), key=lambda i: order[i.severity])
    return " | ".join(i.text for i in items)


def reconcile(checks: list[LinkCheck], plan: list[PlanRow], cfg: Config
              ) -> tuple[list[PlanStat], Summary]:
    tol = int(cfg.rule("over_tolerance", 3))
    keep_extra = max(0, int(cfg.rule("trim_keep_extra", 0)))

    for c in checks:
        c.quality, c.grade = score_quality(c)

    stats: list[PlanStat] = []
    by_plan: dict[int, list[LinkCheck]] = {}
    for c in checks:
        if c.plan is not None:
            by_plan.setdefault(id(c.plan), []).append(c)

    for p in plan:
        st = PlanStat(plan=p, checks=by_plan.get(id(p), []))
        group = [c for c in st.checks if not c.duplicate_of]
        st.reported = len(st.checks)
        st.found = sum(1 for c in group if c.link is not None)

        valid = [c for c in group if c.counts_as_delivered]
        removes = [c for c in group if c.must_remove]
        missing = [c for c in group if c.missing and not c.must_remove]
        unver = [c for c in group if c.link is None and not c.must_remove and not c.missing]

        st.valid = len(valid)
        st.to_remove = len(removes)
        st.not_placed = len(missing)
        st.unverified = len(unver)
        st.shortage = max(0, p.qty - st.valid - st.unverified)
        st.surplus = max(0, st.valid - p.qty)
        st.trim = max(0, st.surplus - keep_extra) if st.surplus > tol else 0

        need = st.shortage
        for c in sorted(removes, key=lambda x: -x.quality):
            verb = "Gỡ link này" if c.link is not None else "Bài/link không còn dùng được – loại khỏi danh sách"
            if need > 0:
                c.action, need = ACT_REMOVE_REPLACE, need - 1
                c.action_detail = f"{verb} và bù 1 textlink mới cùng anchor/URL đích. Lý do: " + _fix_text(c)
            else:
                c.action = ACT_REMOVE
                why = ("phần bù của anchor này đã tính ở link khác" if st.shortage
                       else "số lượng vẫn đủ sau khi gỡ")
                c.action_detail = f"{verb} ({why}). Lý do: " + _fix_text(c)
        for c in missing:
            if need > 0:
                c.action, need = ACT_READD, need - 1
                c.action_detail = ("Bài chưa có link: gắn lại đúng anchor/URL đích trên bài này "
                                   "hoặc bù bằng bài khác. " + _fix_text(c))
            else:
                c.action = ACT_DROP
                c.action_detail = ("Bài chưa có link nhưng số lượng đã đủ – loại khỏi danh sách "
                                   "nghiệm thu. " + _fix_text(c))
        for c in unver:
            c.action = ACT_MANUAL
            c.action_detail = "Mở trình duyệt để xác nhận: " + " | ".join(i.text for i in c.issues)
        st.extra_new = need

        # link hop le: chon link bo bot neu du qua nguong (uu tien bo link can sua, diem thap)
        trim_set: set[int] = set()
        if st.trim:
            ranked = sorted(valid, key=lambda x: (0 if x.needs_fix else 1, x.quality, -x.tier))
            trim_set = {id(x) for x in ranked[: st.trim]}
        for c in valid:
            if id(c) in trim_set:
                c.action = ACT_TRIM
                c.action_detail = (f"Anchor này đã đi {st.valid} link hợp lệ, kế hoạch {p.qty} → dư {st.surplus}. "
                                   f"Đề nghị bỏ link này (điểm chất lượng {c.quality}, hạng {c.grade}) và giữ "
                                   f"{st.valid - st.trim} link điểm cao hơn.")
            elif c.needs_fix:
                c.action = ACT_FIX
                c.action_detail = _fix_text(c)
            else:
                c.action = ACT_KEEP
                c.action_detail = ""

        # trang thai dong ke hoach
        if st.shortage:
            st.status = f"THIẾU {st.shortage}"
        elif st.trim:
            st.status = f"DƯ {st.surplus} – cần bỏ bớt"
        elif st.surplus:
            st.status = f"DƯ {st.surplus} – chấp nhận"
        else:
            st.status = "ĐỦ"
        if st.unverified:
            if st.valid < p.qty and not st.shortage:
                st.status = f"CHỜ XÁC MINH – {st.valid}/{p.qty} chắc chắn, {st.unverified} cần kiểm tra tay"
            else:
                st.status += f" ({st.unverified} cần kiểm tra tay)"

        req: list[str] = []
        if st.to_remove:
            req.append(f"gỡ {st.to_remove} link lỗi")
        if st.shortage:
            req.append(f"bù {st.shortage} link")
        if st.trim:
            req.append(f"bỏ bớt {st.trim} link dư")
        n_fix = sum(1 for c in valid if c.action == ACT_FIX)
        st.need_fix = n_fix
        if n_fix:
            req.append(f"sửa {n_fix} link")
        st.request = "; ".join(req)
        stats.append(st)

    # link khong map duoc vao ke hoach + dong trung
    for c in checks:
        if c.duplicate_of:
            c.action = ACT_DUP
            c.action_detail = f"Trùng với STT {c.duplicate_of} – chỉ nghiệm thu 1 lần."
            continue
        if c.plan is not None:
            continue
        if c.must_remove:
            c.action = ACT_REMOVE
            c.action_detail = "Không thuộc kế hoạch và có lỗi: " + _fix_text(c)
        elif c.missing:
            c.action = ACT_DROP
            c.action_detail = "Không có link và không khớp dòng kế hoạch nào. " + _fix_text(c)
        elif c.link is not None:
            c.action = ACT_CONFIRM
            c.action_detail = ("Link không có trong kế hoạch – đề nghị xác nhận lại hoặc sửa về đúng "
                               "anchor/URL đích. " + _fix_text(c))
        else:
            c.action = ACT_MANUAL
            c.action_detail = "Mở trình duyệt để xác nhận: " + " | ".join(i.text for i in c.issues)

    sm = Summary(tolerance=tol)
    sm.plan_total = sum(p.qty for p in plan)
    sm.plan_rows = len(plan)
    sm.reported = len(checks)
    sm.unique_articles = len({c.row.article_url for c in checks})
    sm.http_ok = sum(1 for c in checks if c.fetch is not None and c.fetch.status == 200)
    sm.link_found = sum(1 for c in checks if c.link is not None)
    sm.valid = sum(1 for c in checks if c.counts_as_delivered and c.plan is not None)
    sm.keep = sum(1 for c in checks if c.action == ACT_KEEP)
    sm.fix = sum(1 for c in checks if c.action == ACT_FIX)
    sm.remove = sum(1 for c in checks if c.action in (ACT_REMOVE, ACT_REMOVE_REPLACE))
    sm.readd = sum(1 for c in checks if c.action in (ACT_READD, ACT_DROP))
    sm.trim = sum(1 for c in checks if c.action == ACT_TRIM)
    sm.manual = sum(1 for c in checks if c.action == ACT_MANUAL)
    sm.off_plan = sum(1 for c in checks if c.plan is None and not c.duplicate_of)
    sm.duplicates = sum(1 for c in checks if c.duplicate_of)
    sm.shortage_total = sum(s.shortage for s in stats)
    sm.surplus_total = sum(s.surplus for s in stats)
    sm.rows_short = sum(1 for s in stats if s.shortage)
    sm.rows_over = sum(1 for s in stats if s.trim)
    sm.rows_ok = sum(1 for s in stats if not s.shortage and not s.trim)
    sm.indexed = sum(1 for c in checks if c.index.status == IDX_YES)
    sm.index_unknown = sum(1 for c in checks if c.index.status == IDX_UNKNOWN
                           and c.fetch is not None and c.fetch.status == 200)
    sm.index_bad = sum(1 for c in checks if c.index.is_bad)
    return stats, sm
