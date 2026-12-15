# -*- coding: utf-8 -*-
"""Cham diem chat luong, doi chieu so luong voi ke hoach va ra de xuat cho tung link."""
from __future__ import annotations

from dataclasses import dataclass, field

from .analyzer import (AN_EXACT, AN_PARTIAL, LinkCheck, SEV_GONE, SEV_MANUAL, SEV_REMOVE, SEV_REPLACE)
from .config import Config
from .extractor import (PL_ADS, PL_BOX, PL_FOOTER, PL_HEADER, PL_IN_BOX, PL_IN_LINE, PL_IN_TEXT,
                        PL_OTHER, PL_SIDEBAR)
from .indexing import IDX_UNKNOWN, IDX_YES
from .loader import PlanRow
from .scope import SC_SITEWIDE
from .textnorm import clean_space

ACT_KEEP = "GIỮ"
ACT_REMOVE = "GỠ"
ACT_REMOVE_REPLACE = "GỠ & BÙ"
ACT_REPLACE_TARGET = "THAY LINK ĐÍCH"
ACT_DROP = "LOẠI KHỎI DANH SÁCH"
ACT_MANUAL = "KIỂM TRA TAY"
ACT_TRIM = "BỎ BỚT (dư)"
ACT_DUP = "BỎ DÒNG TRÙNG"
REQ_TOPUP = "BÙ LINK"
# ten cu
ACT_FIX = ACT_REPLACE_TARGET
ACT_READD = ACT_DROP
ACT_CONFIRM = ACT_REMOVE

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
    actual: int = 0             # so bai thuc te co link thuoc dong nay
    valid: int = 0              # dat yeu cau (giu + thay link dich + bo bot)
    to_remove: int = 0
    replace: int = 0
    dropped: int = 0
    unverified: int = 0
    shortage: int = 0
    surplus: int = 0
    trim: int = 0
    extra_new: int = 0          # so link phai bu them ngoai cac link GO & BU
    status: str = ""

    # ten cu
    @property
    def found(self) -> int:
        return self.actual

    @property
    def need_fix(self) -> int:
        return self.replace

    @property
    def not_placed(self) -> int:
        return self.dropped


@dataclass
class Summary:
    plan_total: int = 0
    plan_rows: int = 0
    reported: int = 0
    unique_articles: int = 0
    http_ok: int = 0
    link_found: int = 0
    valid: int = 0
    fulfilled: int = 0          # tong min(dat, ke hoach) tung anchor
    keep: int = 0
    remove: int = 0
    remove_replace: int = 0
    replace: int = 0
    drop: int = 0
    manual: int = 0
    trim: int = 0
    off_plan: int = 0
    duplicates: int = 0
    shortage_total: int = 0
    surplus_total: int = 0
    rows_short: int = 0
    rows_over: int = 0
    tolerance: int = 3


@dataclass
class PartnerRequest:
    kind: str
    article: str
    anchor: str
    target: str
    todo: str
    reason: str
    stt: str = ""


def _reasons(c: LinkCheck, *sevs: str) -> str:
    return "; ".join(i.text for i in c.issues if i.severity in sevs)


def _scenario(p: PlanRow) -> str:
    return clean_space(f"{p.desc_before} {p.keyword} {p.desc_after}")


def _replace_todo(c: LinkCheck) -> str:
    parts = []
    if c.has("WRONG_TARGET") and c.plan is not None:
        parts.append(f"Đổi URL đích thành {c.plan.target_url}")
    if c.has("VIA_REDIRECT"):
        parts.append("Trỏ link thẳng về URL đích, không qua trang trung gian")
    if c.has("DEST_BROKEN") and not c.has("WRONG_TARGET"):
        tgt = c.plan.target_url if c.plan is not None else "URL đích đang hoạt động bình thường (mã 200)"
        parts.append(f"Link đích đang trả {c.dest_text}: thay bằng {tgt}")
    return ". ".join(parts)


def reconcile(checks: list[LinkCheck], plan: list[PlanRow], cfg: Config
              ) -> tuple[list[PlanStat], Summary]:
    tol = int(cfg.rule("over_tolerance", 3))

    for c in checks:
        c.quality, c.grade = score_quality(c)

    by_plan: dict[int, list[LinkCheck]] = {}
    for c in checks:
        if c.plan is not None:
            by_plan.setdefault(id(c.plan), []).append(c)

    stats: list[PlanStat] = []
    for p in plan:
        st = PlanStat(plan=p, checks=by_plan.get(id(p), []))
        group = [c for c in st.checks if not c.duplicate_of]
        st.reported = len(st.checks)
        st.actual = sum(1 for c in group if c.link is not None)
        valid = [c for c in group if c.counts_as_delivered]
        removes = [c for c in group if c.must_remove]
        dropped = [c for c in group if c.gone]
        unver = [c for c in group if c.manual]
        st.valid, st.to_remove, st.dropped, st.unverified = len(valid), len(removes), len(dropped), len(unver)
        st.shortage = max(0, p.qty - st.valid - st.unverified)
        st.surplus = max(0, st.valid - p.qty)
        st.trim = st.surplus if st.surplus > tol else 0

        need = st.shortage
        for c in sorted(removes, key=lambda x: -x.quality):
            if need > 0:
                c.action, need = ACT_REMOVE_REPLACE, need - 1
                c.action_detail = (f"Gỡ link này và bù 1 link mới đúng kịch bản \"{_scenario(p)}\" → "
                                   f"{p.target_url}")
            else:
                c.action = ACT_REMOVE
                c.action_detail = f"Gỡ link \"{c.link.anchor}\" khỏi bài (số lượng của anchor này vẫn đủ)"
        st.extra_new = need

        trim_ids: set[int] = set()
        if st.trim:
            ranked = sorted(valid, key=lambda x: (0 if x.needs_replace else 1, x.quality))
            trim_ids = {id(x) for x in ranked[: st.trim]}
        for c in valid:
            if id(c) in trim_ids:
                c.action = ACT_TRIM
                c.action_detail = (f"Bỏ link này: anchor đã có {st.valid}/{p.qty} link đạt, dư {st.surplus} "
                                   f"(vượt ngưỡng {tol}); giữ lại các link điểm cao hơn")
            elif c.needs_replace:
                c.action = ACT_REPLACE_TARGET
                c.action_detail = _replace_todo(c)
                st.replace += 1
            else:
                c.action, c.action_detail = ACT_KEEP, ""

        parts = []
        if st.shortage:
            parts.append(f"Thiếu {st.shortage} – cần bù")
        elif st.trim:
            parts.append(f"Dư {st.surplus} – bỏ bớt {st.trim}")
        elif st.surplus:
            parts.append(f"Dư {st.surplus} – chấp nhận")
        else:
            parts.append("Đủ")
        if st.replace:
            parts.append(f"{st.replace} link cần thay link đích")
        if st.unverified:
            parts.append(f"{st.unverified} bài cần kiểm tra tay")
        st.status = "; ".join(parts)
        stats.append(st)

    for c in checks:
        if c.duplicate_of:
            c.action = ACT_DUP
            c.action_detail = f"Trùng với STT {c.duplicate_of}, chỉ tính 1 lần"
        elif c.gone:
            c.action = ACT_DROP
            c.action_detail = "Loại bài này khỏi danh sách nghiệm thu"
        elif c.manual:
            c.action = ACT_MANUAL
            c.action_detail = "Mở trình duyệt kiểm tra lại bài báo: " + _reasons(c, SEV_MANUAL)
        elif c.plan is None and c.link is not None:
            c.action = ACT_REMOVE
            c.action_detail = f"Gỡ link \"{c.link.anchor}\" (không thuộc kế hoạch)"

    sm = Summary(tolerance=tol)
    sm.plan_total = sum(p.qty for p in plan)
    sm.plan_rows = len(plan)
    sm.reported = len(checks)
    sm.unique_articles = len({c.row.article_url for c in checks})
    sm.http_ok = sum(1 for c in checks if c.fetch is not None and c.fetch.status == 200)
    sm.link_found = sum(1 for c in checks if c.link is not None)
    sm.valid = sum(s.valid for s in stats)
    sm.fulfilled = sum(min(s.valid, s.plan.qty) for s in stats)
    sm.keep = sum(1 for c in checks if c.action == ACT_KEEP)
    sm.remove = sum(1 for c in checks if c.action == ACT_REMOVE)
    sm.remove_replace = sum(1 for c in checks if c.action == ACT_REMOVE_REPLACE)
    sm.replace = sum(1 for c in checks if c.action == ACT_REPLACE_TARGET)
    sm.drop = sum(1 for c in checks if c.action == ACT_DROP)
    sm.manual = sum(1 for c in checks if c.action == ACT_MANUAL)
    sm.trim = sum(1 for c in checks if c.action == ACT_TRIM)
    sm.off_plan = sum(1 for c in checks if c.plan is None and c.link is not None and not c.duplicate_of)
    sm.duplicates = sum(1 for c in checks if c.duplicate_of)
    sm.shortage_total = sum(s.shortage for s in stats)
    sm.surplus_total = sum(s.surplus for s in stats)
    sm.rows_short = sum(1 for s in stats if s.shortage)
    sm.rows_over = sum(1 for s in stats if s.trim)
    return stats, sm


def partner_requests(checks: list[LinkCheck], stats: list[PlanStat]) -> list[PartnerRequest]:
    """Bang yeu cau gui doi tac: Loai yeu cau, Link bao, Anchor, URL dich, Viec can lam, Ly do."""
    out: list[PartnerRequest] = []

    def art(c: LinkCheck) -> str:
        fr = c.fetch
        return fr.final_url if (fr is not None and fr.redirected_elsewhere) else c.row.article_url

    for c in checks:
        a = c.action
        if a in (ACT_REMOVE, ACT_REMOVE_REPLACE):
            out.append(PartnerRequest(a, art(c), c.link.anchor if c.link else c.row.anchor_hint,
                                      c.link.target_url if c.link else "", c.action_detail,
                                      _reasons(c, SEV_REMOVE), c.row.stt))
        elif a == ACT_REPLACE_TARGET:
            want = c.plan.target_url if c.plan is not None else ""
            out.append(PartnerRequest(a, art(c), c.link.anchor, want or c.link.target_url,
                                      c.action_detail, _reasons(c, SEV_REPLACE), c.row.stt))
        elif a == ACT_DROP:
            out.append(PartnerRequest(a, c.row.article_url, c.row.anchor_hint,
                                      c.plan.target_url if c.plan is not None else c.row.target_url_hint,
                                      "Bài không được tính vào nghiệm thu" + (
                                          " – phần thiếu (nếu có) xem dòng BÙ LINK" if c.plan is not None else ""),
                                      _reasons(c, SEV_GONE), c.row.stt))
        elif a == ACT_TRIM:
            out.append(PartnerRequest(a, art(c), c.link.anchor, c.link.target_url, c.action_detail,
                                      "Vượt số lượng kế hoạch", c.row.stt))
    for st in stats:
        if st.extra_new:
            p = st.plan
            out.append(PartnerRequest(REQ_TOPUP, "(bài mới)", _scenario(p), p.target_url,
                                      f"Đi thêm {st.extra_new} link mới đúng kịch bản, anchor \"{p.keyword}\"",
                                      f"Kế hoạch {p.qty} link, hiện đạt {st.valid}"
                                      + (f" (+{st.unverified} chờ kiểm tra tay)" if st.unverified else "")
                                      + f" – thiếu {st.extra_new}", f"KH {p.stt}"))
    order = {ACT_REMOVE_REPLACE: 0, REQ_TOPUP: 1, ACT_REMOVE: 2, ACT_REPLACE_TARGET: 3, ACT_DROP: 4, ACT_TRIM: 5}
    out.sort(key=lambda r: order.get(r.kind, 9))
    return out
