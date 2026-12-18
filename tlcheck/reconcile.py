# -*- coding: utf-8 -*-
"""Cham diem chat luong, doi chieu so luong voi ke hoach va ra de xuat cho tung link."""
from __future__ import annotations

from dataclasses import dataclass, field

from .analyzer import AN_EXACT, AN_PARTIAL, LinkCheck, SEV_GONE, SEV_MANUAL, SEV_REMOVE
from .config import Config
from .extractor import (PL_ADS, PL_BOX, PL_FOOTER, PL_HEADER, PL_IN_BOX, PL_IN_LINE, PL_IN_TEXT,
                        PL_OTHER, PL_SIDEBAR)
from .indexing import IDX_UNKNOWN, IDX_YES
from .loader import PlanRow
from .scope import SC_SITEWIDE
from .textnorm import clean_space, url_key

# Doi tac khong sua duoc goi textlink da dat (khong doi anchor / URL dich tren cung mot ID),
# nen chi con 3 huong: link dat thi GIU, link chua dat thi XOA, anchor thieu thi BU bang goi moi.
ACT_KEEP = "GIỮ"
# Go link khoi bai va loai bai loi / khong co link deu gop chung thanh XOA LINK;
# phan biet bang cot Ly do (c.gone = bai 4xx hoac khong co link).
ACT_REMOVE = "XÓA LINK"
ACT_DROP = ACT_REMOVE
ACT_MANUAL = "KIỂM TRA LẠI"
ACT_DUP = "BỎ DÒNG TRÙNG"
ACT_TOPUP = "BÙ"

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
    valid: int = 0              # link dat yeu cau (truoc khi cat phan du)
    kept: int = 0               # link giu lai
    to_remove: int = 0          # link phai go (khong dat + cat phan du)
    trim: int = 0               # trong to_remove: so link go vi du
    dropped: int = 0
    unverified: int = 0         # bai chua kiem tra duoc (5xx / khong ket noi)
    shortage: int = 0           # so link can bu
    surplus: int = 0
    topup_target: str = ""      # URL dich dung cho goi bu (URL ke hoach, hoac URL moi neu URL cu chuyen huong)
    topup_note: str = ""
    status: str = ""


@dataclass
class Summary:
    plan_total: int = 0
    plan_rows: int = 0
    reported: int = 0
    unique_articles: int = 0
    http_ok: int = 0
    link_found: int = 0
    valid: int = 0
    fulfilled: int = 0          # tong min(giu, ke hoach) tung anchor
    keep: int = 0
    remove: int = 0
    trim: int = 0               # trong remove: go vi du
    drop: int = 0
    manual: int = 0
    off_plan: int = 0
    duplicates: int = 0
    shortage_total: int = 0
    topup_rows: int = 0
    surplus_total: int = 0
    tolerance: int = 3


@dataclass
class RemoveRequest:
    """Danh sach 1: bao yeu cau go (hoac loai khoi danh sach nghiem thu)."""
    kind: str
    article: str
    anchor: str
    target: str
    reason: str
    stt: str = ""


@dataclass
class TopupRequest:
    """Danh sach 2: textlink thieu can bu, cung dinh dang file ke hoach."""
    before: str
    keyword: str
    after: str
    dofollow: bool
    target: str
    qty: int
    note: str
    plan_stt: str = ""


def _reasons(c: LinkCheck, *sevs: str) -> str:
    return "; ".join(i.text for i in c.issues if i.severity in sevs)


def _topup_target(st: PlanStat) -> None:
    """Neu bam thu thay URL dich ke hoach chuyen huong / loi thi goi bu dung URL moi hoac canh bao."""
    p = st.plan
    st.topup_target = p.target_url
    for c in st.checks:
        if c.link is None or not c.dest_text or url_key(c.link.target_url) != p.target_key:
            continue
        if c.dest_status == 200 and c.dest_redirected and c.dest_final:
            st.topup_target = c.dest_final
            st.topup_note = f"URL kế hoạch {p.target_url} đang chuyển hướng ({c.dest_text}) sang URL này"
        elif c.dest_status != 200:
            st.topup_note = (f"URL đích kế hoạch đang lỗi ({c.dest_text}) – cần chọn URL khác trước khi gửi")
        return


def reconcile(checks: list[LinkCheck], plan: list[PlanRow], cfg: Config
              ) -> tuple[list[PlanStat], Summary]:
    tol = int(cfg.rule("over_tolerance", 3))

    for c in checks:
        c.quality, c.grade = score_quality(c)
        c.action = c.action_detail = c.action_reason = ""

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
        st.valid = len(valid)
        st.dropped = sum(1 for c in group if c.gone)
        st.unverified = sum(1 for c in group if c.manual)
        st.surplus = max(0, st.valid - p.qty)
        st.trim = st.surplus if st.surplus > tol else 0

        for c in removes:
            c.action = ACT_REMOVE
            c.action_detail = "Gỡ link khỏi bài"
            c.action_reason = _reasons(c, SEV_REMOVE)

        trim_ids = {id(x) for x in sorted(valid, key=lambda x: x.quality)[: st.trim]}
        for c in valid:
            if id(c) in trim_ids:
                c.action = ACT_REMOVE
                c.action_detail = "Gỡ link khỏi bài (dư so với kế hoạch)"
                c.action_reason = (f"Dư link: anchor \"{p.keyword}\" kế hoạch {p.qty} link, đang có {st.valid} "
                                   f"link đạt (dư {st.surplus}, vượt ngưỡng +{tol}); giữ lại các link chất lượng cao hơn")
            else:
                c.action, c.action_detail = ACT_KEEP, ""
        st.kept = st.valid - st.trim
        st.to_remove = len(removes) + st.trim + st.dropped    # moi link "XOA LINK" cua anchor nay
        st.shortage = max(0, p.qty - st.kept - st.unverified)
        _topup_target(st)

        if st.shortage:
            parts = [f"Thiếu {st.shortage} – cần bù {st.shortage}"]
        elif st.trim:
            parts = [f"Dư {st.surplus} – xóa {st.trim}"]
        elif st.surplus:
            parts = [f"Dư {st.surplus} – chấp nhận"]
        else:
            parts = ["Đủ"]
        if st.unverified:
            parts.append(f"{st.unverified} bài chờ kiểm tra lại")
        st.status = "; ".join(parts)
        stats.append(st)

    for c in checks:
        if c.duplicate_of:
            c.action = ACT_DUP
            c.action_detail = f"Trùng với STT {c.duplicate_of}, chỉ tính 1 lần"
        elif c.gone:
            c.action = ACT_DROP
            c.action_detail = ""
            c.action_reason = _reasons(c, SEV_GONE)
        elif c.manual:
            c.action = ACT_MANUAL
            c.action_detail = ("Tick chọn bài này rồi bấm “Kiểm tra lại” (hoặc mở trình duyệt kiểm tra): "
                               + _reasons(c, SEV_MANUAL))
        elif c.plan is None and c.link is not None:
            c.action = ACT_REMOVE
            c.action_detail = "Gỡ link khỏi bài"
            c.action_reason = _reasons(c, SEV_REMOVE) or "Link không thuộc kế hoạch"

    sm = Summary(tolerance=tol)
    sm.plan_total = sum(p.qty for p in plan)
    sm.plan_rows = len(plan)
    sm.reported = len(checks)
    sm.unique_articles = len({c.row.article_url for c in checks})
    sm.http_ok = sum(1 for c in checks if c.fetch is not None and c.fetch.status == 200)
    sm.link_found = sum(1 for c in checks if c.link is not None)
    sm.valid = sum(s.valid for s in stats)
    sm.fulfilled = sum(min(s.kept, s.plan.qty) for s in stats)
    sm.keep = sum(1 for c in checks if c.action == ACT_KEEP)
    sm.remove = sum(1 for c in checks if c.action == ACT_REMOVE)
    sm.trim = sum(s.trim for s in stats)
    sm.drop = sum(1 for c in checks if c.gone and not c.duplicate_of)    # trong remove: bai loi / khong co link
    sm.manual = sum(1 for c in checks if c.action == ACT_MANUAL)
    sm.off_plan = sum(1 for c in checks if c.plan is None and c.link is not None and not c.duplicate_of)
    sm.duplicates = sum(1 for c in checks if c.duplicate_of)
    sm.shortage_total = sum(s.shortage for s in stats)
    sm.topup_rows = sum(1 for s in stats if s.shortage)
    sm.surplus_total = sum(s.surplus for s in stats)
    return stats, sm


def removal_requests(checks: list[LinkCheck]) -> list[RemoveRequest]:
    """Danh sach 1 gui doi tac: link bao can xoa (link chua dat, bai loi, bai khong co link)."""
    out: list[RemoveRequest] = []
    for c in checks:
        if c.action != ACT_REMOVE:
            continue
        if c.gone or c.link is None:
            out.append(RemoveRequest(ACT_REMOVE, c.row.article_url, c.row.anchor_hint,
                                     c.row.target_url_hint or (c.plan.target_url if c.plan is not None else ""),
                                     c.action_reason, c.row.stt))
            continue
        reason = c.action_reason
        fr = c.fetch
        if fr is not None and fr.redirected_elsewhere and fr.status == 200:
            reason += f" (bài đã chuyển sang {fr.final_url})"
        out.append(RemoveRequest(ACT_REMOVE, c.row.article_url, c.link.anchor, c.link.target_url, reason, c.row.stt))
    return out


def topup_requests(stats: list[PlanStat]) -> list[TopupRequest]:
    """Danh sach 2 gui doi tac: textlink con thieu, trinh bay nhu file ke hoach de trien khai goi moi."""
    out: list[TopupRequest] = []
    for st in stats:
        if not st.shortage:
            continue
        p = st.plan
        note = f"Kế hoạch {p.qty} link, đang đạt {st.kept}"
        if st.unverified:
            note += f", {st.unverified} bài chờ kiểm tra lại"
        if st.topup_note:
            note += ". " + st.topup_note
        out.append(TopupRequest(p.desc_before, p.keyword, p.desc_after, p.dofollow, st.topup_target,
                                st.shortage, note, p.stt))
    return out
