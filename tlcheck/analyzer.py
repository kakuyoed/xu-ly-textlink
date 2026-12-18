# -*- coding: utf-8 -*-
"""Ra soat tung link bao: tai trang -> tim link -> so voi ke hoach -> ghi nhan van de."""
from __future__ import annotations

import time

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable

from .config import Config
from .extractor import (FoundLink, PageInfo, PL_FOOTER, PL_HEADER, PL_IN_BOX, PL_IN_LINE,
                        PL_IN_TEXT, parse_page)
from .fetcher import Fetcher, FetchResult
from .indexing import IDX_BLOCKED, IDX_NO, IndexChecker, IndexResult
from .loader import DeployedRow, PlanRow
from .scope import ScopeProber, ScopeResult
from .textnorm import (clean_space, contains_phrase, loose_key, norm_key, registrable_domain,
                       similarity, url_key, word_count)
from .topical import REL_NONE, REL_PART, REL_TOXIC, REL_UNKNOWN, TopicResult, score_topic

# muc do nghiem trong
SEV_GONE = "LOẠI"         # bai 4xx / khong co link -> loai khoi danh sach
SEV_MANUAL = "KIỂM TRA LẠI"  # 5xx / khong ket noi duoc -> tick kiem tra lai
SEV_REMOVE = "GỠ"          # link khong dat (sai chu de, sai anchor, an...) -> go (va bu neu thieu)
SEV_REPLACE = "THAY LINK ĐÍCH"  # khong con dung: doi tac khong doi duoc URL tren goi da dat
SEV_WARN = "LƯU Ý"         # khong bat buoc xu ly
SEV_INFO = "THÔNG TIN"
# ten cu (giu cho ma cu con tham chieu)
SEV_MISSING = SEV_GONE
SEV_FIX = SEV_REPLACE

TOPIC_OK = "Khớp chủ đề"
TOPIC_BAD = "Không liên quan"

AN_EXACT = "Khớp chính xác"
AN_PARTIAL = "Khớp một phần"
AN_WRONG = "Sai anchor"
AN_OFFPLAN = "Ngoài kế hoạch"
AN_NA = "—"


@dataclass
class Issue:
    code: str
    severity: str
    text: str


@dataclass
class LinkCheck:
    row: DeployedRow
    domain: str = ""
    tier: int = 3
    tier_label: str = ""
    fetch: FetchResult | None = None
    page: PageInfo | None = None
    topic: TopicResult = field(default_factory=TopicResult)
    index: IndexResult = field(default_factory=IndexResult)
    scope: ScopeResult = field(default_factory=ScopeResult)
    link: FoundLink | None = None
    other_links: list[FoundLink] = field(default_factory=list)
    repeat_on_page: int = 0
    plan: PlanRow | None = None
    anchor_sim: float = 0.0
    anchor_status: str = AN_NA
    report_sim: float = 0.0            # anchor thuc te so voi anchor doi tac bao
    target_ok: bool | None = None
    target_note: str = ""
    dest_status: int = 0
    dest_final: str = ""
    dest_note: str = ""
    dest_text: str = ""                # cot 'Trang thai link dich' (de trong neu khong bam thu)
    dest_redirected: bool = False
    context_status: str = AN_NA
    anchor_ok: bool | None = None      # anchor gan link giong 100% tu khoa ke hoach
    url_ok: bool | None = None         # URL dich dung 100% URL ke hoach
    ctx_ok: bool | None = None         # mo ta truoc/sau dung kich ban
    topic_verdict: str = ""            # Khop chu de / Khong lien quan
    duplicate_of: str = ""
    issues: list[Issue] = field(default_factory=list)
    quality: int = 0
    grade: str = ""
    action: str = ""
    action_detail: str = ""
    action_reason: str = ""            # ly do gui doi tac (cot "Ly do")

    # ------------------------------------------------------------ helper ---
    def add(self, code: str, severity: str, text: str) -> None:
        if not any(i.code == code for i in self.issues):
            self.issues.append(Issue(code, severity, text))

    def has(self, *codes: str) -> bool:
        return any(i.code in codes for i in self.issues)

    @property
    def severities(self) -> set[str]:
        return {i.severity for i in self.issues}

    @property
    def gone(self) -> bool:
        """4xx hoac khong co link -> loai khoi danh sach."""
        return SEV_GONE in self.severities

    @property
    def manual(self) -> bool:
        return SEV_MANUAL in self.severities and not self.gone

    @property
    def must_remove(self) -> bool:
        return SEV_REMOVE in self.severities and not self.gone and not self.manual

    @property
    def needs_replace(self) -> bool:
        return SEV_REPLACE in self.severities and not self.must_remove and not self.gone

    # ten cu
    @property
    def missing(self) -> bool:
        return self.gone

    @property
    def needs_fix(self) -> bool:
        return self.needs_replace

    @property
    def counts_as_delivered(self) -> bool:
        """Link dat yeu cau (giu nguyen hoac chi can thay link dich)."""
        return (self.link is not None and not self.must_remove and not self.gone
                and not self.manual and not self.duplicate_of)

    @property
    def plan_ok_text(self) -> str:
        """Cot 'Dung ke hoach?'"""
        if self.link is None:
            return ""
        if self.plan is None:
            return "Không có trong kế hoạch"
        bad = []
        if self.anchor_ok is False:
            bad.append("Anchor không khớp")
        if self.url_ok is False:
            bad.append("URL đích sai")
        if self.ctx_ok is False:
            bad.append("Ngữ cảnh sai kịch bản")
        return "Đúng" if not bad else " / ".join(bad)

    @property
    def issue_text(self) -> str:
        order = {SEV_GONE: 0, SEV_MANUAL: 1, SEV_REMOVE: 2, SEV_REPLACE: 3, SEV_WARN: 4, SEV_INFO: 5}
        items = sorted(self.issues, key=lambda i: order.get(i.severity, 9))
        return "\n".join(f"[{i.severity}] {i.text}" for i in items)


# --------------------------------------------------------------------------- #
class Analyzer:
    def __init__(self, cfg: Config, fetcher: Fetcher, plan: list[PlanRow],
                 index_checker: IndexChecker, scope_prober: ScopeProber,
                 check_dest: bool = True):
        self.cfg = cfg
        self.fetcher = fetcher
        self.plan = plan
        self.index_checker = index_checker
        self.scope_prober = scope_prober
        self.check_dest = check_dest
        self.th_exact = float(cfg.rule("anchor_exact", 0.97))
        self.th_part = float(cfg.rule("anchor_partial", 0.85))
        self.th_ctx = float(cfg.rule("context_match", 0.60))
        self.max_out = int(cfg.rule("max_outbound_in_content", 8))
        self.max_words = int(cfg.rule("natural_anchor_max_words", 12))
        self._by_target: dict[str, list[PlanRow]] = {}
        for p in plan:
            self._by_target.setdefault(p.target_key, []).append(p)

    # ------------------------------------------------------------------ run
    def run(self, rows: list[DeployedRow],
            progress: Callable[[int, int, str], None] | None = None) -> list[LinkCheck]:
        # B1: tai + boc tach tung URL bai bao (1 lan cho moi URL, chay song song)
        unique = list(dict.fromkeys(r.article_url for r in rows))
        fetched: dict[str, tuple[FetchResult, PageInfo | None]] = {}
        workers = max(1, int(self.cfg.http("workers", 8)))
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(self._load, u): u for u in unique}
            for fut in as_completed(futs):
                u = futs[fut]
                try:
                    fetched[u] = fut.result()
                except Exception as exc:  # khong de 1 trang loi lam hong ca dot
                    fetched[u] = (FetchResult(url=u, error=f"Lỗi xử lý: {type(exc).__name__}"), None)
                done += 1
                if progress:
                    progress(done, len(unique), u)

        # B2: ghep tung dong bao cao voi link tim thay (tuan tu de khong gan trung link)
        used: dict[str, set[int]] = {}
        seen_pairs: dict[tuple[str, str], str] = {}
        checks: list[LinkCheck] = []
        for r in rows:
            fr, page = fetched[r.article_url]
            c = LinkCheck(row=r, fetch=fr, page=page)
            c.domain = registrable_domain(r.article_url)
            c.tier = self.cfg.tier_of(c.domain)
            c.tier_label = self.cfg.tier_label(c.domain)

            pair = (url_key(r.article_url), loose_key(r.anchor_hint))
            if pair in seen_pairs:
                c.duplicate_of = seen_pairs[pair]
            else:
                seen_pairs[pair] = r.stt or str(r.source_row)

            self._check_http(c)
            if page is not None and fr.status == 200 and not c.gone:
                self._pick_link(c, used.setdefault(r.article_url, set()))
                if c.link is not None:
                    c.topic = score_topic(page, self.cfg)
            self._match_plan(c)
            checks.append(c)

        # B3: chi lam them cac viec can mang (chan index, pham vi lap, bam thu link dich) khi co link
        def enrich(c: LinkCheck) -> None:
            if c.link is None or c.page is None:
                return
            c.index = self.index_checker.check(c.fetch.final_url or c.row.article_url, c.fetch, c.page)
            c.scope = self.scope_prober.probe(c.fetch.final_url or c.row.article_url, c.page, c.link)
            if self.check_dest:
                self._check_dest(c)

        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(enrich, checks))

        for c in checks:
            self._judge(c)
        return checks

    # -------------------------------------------------------------- B1 load
    def _load(self, url: str) -> tuple[FetchResult, PageInfo | None]:
        fr = self.fetcher.get_article(url)
        page = None
        if fr.status == 200 and fr.content and fr.is_html:
            page = parse_page(fr.content, fr.final_url or url, self.cfg)
            if not page.target_links:
                # Truoc khi ket luan "khong co link" (-> loai khoi danh sach), tai lai 1 lan:
                # mot so bao doi khoi sidebar/quang cao giua cac lan tai hoac tra trang rut gon khi bi goi doan.
                time.sleep(float(self.cfg.http("no_link_retry_delay", 2.0)))
                fr2 = self.fetcher.get(url, use_cache=False, variant="#lan-2")
                if fr2.status == 200 and fr2.content and fr2.is_html:
                    page2 = parse_page(fr2.content, fr2.final_url or url, self.cfg)
                    if page2.target_links:
                        return fr2, page2
        return fr, page

    # ----------------------------------------------------------------- HTTP
    def _check_http(self, c: LinkCheck) -> None:
        """Buoc 1: 4xx -> loai; 5xx / khong ket noi -> kiem tra tay; 3xx -> theo link moi."""
        fr = c.fetch
        if fr is None or fr.status == 0:
            err = fr.error if fr else "không rõ lỗi"
            if fr is not None and err.startswith("Redirect lòng vòng"):
                c.add("HTTP_DEAD", SEV_GONE, f"Bài báo chuyển hướng lòng vòng, không mở được ({err})")
            else:
                c.add("HTTP_UNREACHABLE", SEV_MANUAL,
                      f"Công cụ không kết nối được tới bài báo ({err}) – mở trình duyệt để xác nhận")
            return
        if 400 <= fr.status < 500:
            c.add("HTTP_4XX", SEV_GONE, f"Bài báo trả mã {fr.status}")
            return
        if fr.status >= 500:
            c.add("HTTP_5XX", SEV_MANUAL, f"Máy chủ báo trả mã {fr.status} – mở trình duyệt để xác nhận")
            return
        if fr.status != 200:
            c.add("HTTP_OTHER", SEV_MANUAL, f"Bài báo trả mã {fr.status} – mở trình duyệt để xác nhận")
            return
        if c.page is not None and c.page.soft_404:
            c.add("SOFT_404", SEV_GONE, "Trang trả mã 200 nhưng nội dung là trang báo lỗi/không tìm thấy")
            return
        if c.page is None:
            c.add("NOT_HTML", SEV_MANUAL, "Link không phải trang HTML – mở trình duyệt để xác nhận")
            return
        if fr.redirected_elsewhere:
            c.add("REDIRECT", SEV_INFO, f"Bài đã đổi địa chỉ, cập nhật link mới: {fr.final_url}")

    # ------------------------------------------------------- chon link khop
    def _pick_link(self, c: LinkCheck, used: set[int]) -> None:
        page = c.page
        assert page is not None
        links = page.target_links
        if not links:
            return
        hint = c.row.anchor_hint
        hint_target = url_key(c.row.target_url_hint) if c.row.target_url_hint else ""

        def rank(i: int) -> tuple:
            l = links[i]
            s = similarity(l.anchor, hint) if hint else 0.0
            t = 1 if (hint_target and l.target_key == hint_target) else 0
            in_plan = 1 if l.target_key in self._by_target else 0
            return (0 if l.hidden else 1, round(s, 3), t, in_plan, -i)

        free = [i for i in range(len(links)) if i not in used]
        pool = free or list(range(len(links)))
        best = max(pool, key=rank)
        used.add(best)
        c.link = links[best]
        c.report_sim = similarity(c.link.anchor, hint) if hint else 0.0
        c.other_links = [l for i, l in enumerate(links) if i != best]
        c.repeat_on_page = sum(
            1 for l in links
            if l.target_key == c.link.target_key and loose_key(l.anchor) == loose_key(c.link.anchor)
        )

    # --------------------------------------------------------- khop ke hoach
    def _best_by_keyword(self, text: str, rows: list[PlanRow]) -> tuple[PlanRow | None, float]:
        best, best_s = None, 0.0
        for p in rows:
            s = similarity(p.keyword, text)
            if s > best_s:
                best, best_s = p, s
        return best, best_s

    def _match_plan(self, c: LinkCheck) -> None:
        hint = c.row.anchor_hint
        if c.link is None:
            # khong co link tren trang: xac dinh dong ke hoach theo anchor doi tac bao
            if hint:
                p, s = self._best_by_keyword(hint, self.plan)
                if p is not None and s >= self.th_part:
                    c.plan = p
            if c.plan is None and c.row.target_url_hint:
                cands = self._by_target.get(url_key(c.row.target_url_hint), [])
                if cands:
                    c.plan = cands[0]
            return

        link = c.link
        same_target = self._by_target.get(link.target_key, [])
        if same_target:
            p, s = self._best_by_keyword(link.anchor, same_target)
            c.plan, c.anchor_sim, c.target_ok = p, s, True
            if s >= self.th_exact:
                c.anchor_status = AN_EXACT
            elif s >= self.th_part:
                c.anchor_status = AN_PARTIAL
            else:
                c.anchor_status = AN_WRONG
                # 1) doi tac bao 1 anchor co trong ke hoach cho dung URL nay -> dong ho dinh di, sai anchor
                hp, hs = self._best_by_keyword(hint, same_target) if hint else (None, 0.0)
                if hp is not None and hs >= self.th_part:
                    c.plan, c.anchor_sim = hp, similarity(hp.keyword, link.anchor)
                    return
                # 2) anchor nay la tu khoa cua mot dong ke hoach KHAC -> anchor dung, gan nham URL dich
                op, os_ = self._best_by_keyword(link.anchor, self.plan)
                if op is not None and os_ >= self.th_part:
                    c.plan, c.anchor_sim, c.target_ok = op, os_, False
                    c.anchor_status = AN_EXACT if os_ >= self.th_exact else AN_PARTIAL
                    c.target_note = f"Kế hoạch: {op.target_url} | Thực tế: {link.target_url}"
            return

        # URL dich khong co trong ke hoach -> thu tim theo anchor
        p, s = self._best_by_keyword(link.anchor, self.plan)
        if p is not None and s >= self.th_part:
            c.plan, c.anchor_sim, c.target_ok = p, s, False
            c.anchor_status = AN_EXACT if s >= self.th_exact else AN_PARTIAL
            c.target_note = f"Kế hoạch: {p.target_url} | Thực tế: {link.target_url}"
        else:
            c.anchor_status = AN_OFFPLAN
            c.target_ok = False
            c.target_note = "URL đích và anchor đều không có trong kế hoạch"

    # ----------------------------------------------------- bam thu link dich
    def _check_dest(self, c: LinkCheck) -> None:
        """Bam thu link dich thuc te tren trang."""
        assert c.link is not None
        res = self.fetcher.get(c.link.target_url or c.link.href)
        c.dest_status = res.status
        c.dest_final = res.final_url
        c.dest_redirected = res.status == 200 and res.redirected_elsewhere
        if res.status == 0:
            c.dest_text = "Lỗi kết nối"
            c.dest_note = f"không mở được link đích ({res.error})"
        elif res.redirected_elsewhere and res.chain:
            c.dest_text = f"{res.chain[0][0]} → {res.status}"
            c.dest_note = f"link đích chuyển hướng ({c.dest_text}) sang {res.final_url}"
        else:
            c.dest_text = str(res.status)
            c.dest_note = "" if res.status == 200 else f"link đích trả mã {res.status}"

    # ---------------------------------------------------------- nhan dinh
    def _judge(self, c: LinkCheck) -> None:
        page, link, plan = c.page, c.link, c.plan

        if c.duplicate_of:
            c.add("DUPLICATE", SEV_INFO,
                  f"Dòng trùng lặp với STT {c.duplicate_of} (cùng link báo, cùng anchor) – chỉ tính 1 lần")
        if c.gone or c.manual:
            return

        # ---- Buoc 2: co link ve site khong
        if link is None:
            if page is not None and page.target_mentioned_in_source:
                c.add("NO_LINK", SEV_GONE,
                      f"Không có link về {self.cfg.target_domain} (mã nguồn có nhắc tên miền – có thể link "
                      "chèn bằng JavaScript, nên mở tay xem lại)")
            else:
                c.add("NO_LINK", SEV_GONE, f"Không có link về {self.cfg.target_domain} trên trang")
            return

        # ---- Buoc 3: chi tiet
        # chu de: 2 muc
        if c.topic.label == REL_UNKNOWN:
            c.topic_verdict = "Không đủ nội dung"
            c.add("TOPIC_UNKNOWN", SEV_WARN, "Không đọc được nội dung bài để đánh giá chủ đề")
        elif c.topic.label == REL_TOXIC:
            c.topic_verdict = TOPIC_BAD
            c.add("TOPIC_TOXIC", SEV_REMOVE, f"Bài thuộc chủ đề cấm – {c.topic.explain}")
        elif c.topic.score >= self.cfg.min_relevant:
            c.topic_verdict = TOPIC_OK
        else:
            c.topic_verdict = TOPIC_BAD
            c.add("TOPIC_OFF", SEV_REMOVE, f"Bài không liên quan chủ đề – {c.topic.explain}")

        if link.hidden:
            c.add("HIDDEN", SEV_REMOVE, f"Link bị ẩn với người đọc ({link.hidden_reason})")
        if c.index.status == IDX_BLOCKED:
            c.add("NOINDEX", SEV_REMOVE, f"Trang bị chặn index – {c.index.detail}")
        elif c.index.status == IDX_NO:
            c.add("NOT_INDEXED", SEV_REMOVE, f"Trang chưa được Google index – {c.index.detail}")

        # dung ke hoach? (anchor / URL dich / ngu canh) – so khop 100%
        if plan is None:
            c.add("OFF_PLAN", SEV_REMOVE,
                  f"Anchor \"{link.anchor}\" → {link.target_url} không có trong kế hoạch")
        else:
            c.anchor_ok = norm_key(link.anchor) == norm_key(plan.keyword)
            c.url_ok = link.target_key == plan.target_key
            c.ctx_ok = self._context_ok(link, plan)
            if not c.anchor_ok:
                c.add("WRONG_ANCHOR", SEV_REMOVE,
                      f"Anchor không khớp: kế hoạch \"{plan.keyword}\", thực tế \"{link.anchor}\"")
            if c.ctx_ok is False:
                c.add("CONTEXT_OFF", SEV_REMOVE,
                      f"Ngữ cảnh sai kịch bản: kế hoạch \"{self._scenario(plan)}\", "
                      f"thực tế \"{clean_space(link.context_before + ' ' + link.anchor + ' ' + link.context_after)}\"")
            if not c.url_ok:
                c.add("WRONG_TARGET", SEV_REMOVE,
                      f"URL đích sai: đang trỏ {link.target_url}, kế hoạch {plan.target_url}")

        if link.via_redirect:
            c.add("VIA_REDIRECT", SEV_REMOVE,
                  f"Link đi qua trang trung gian ({link.href[:90]}), không trỏ thẳng về URL đích")
        if c.dest_text and (c.dest_status != 200 or c.dest_redirected):
            c.add("DEST_BROKEN", SEV_REMOVE, f"Link đích hoạt động bất thường: {c.dest_note}")

        if plan is not None and plan.dofollow and link.nofollow:
            c.add("NOFOLLOW", SEV_REMOVE, f"Kế hoạch dofollow nhưng link là nofollow (rel=\"{link.rel}\")")

        # luu y (khong doi de xuat)
        if link.placement == PL_FOOTER:
            c.add("PLACE_FOOTER", SEV_WARN, "Link đặt ở footer")
        if c.scope.replicated:
            c.add("REPLICATED", SEV_WARN, f"{c.scope.label}: {c.scope.detail}")
        if page is not None and page.outbound_in_content > self.max_out:
            c.add("MANY_OUTBOUND", SEV_WARN,
                  f"Thân bài có {page.outbound_in_content} link dofollow ra site khác (dấu hiệu bài bán link)")
        if c.other_links:
            extra = "; ".join(f"\"{l.anchor}\" → {l.target_url}" for l in c.other_links[:3])
            c.add("OTHER_LINKS", SEV_INFO, f"Trang còn {len(c.other_links)} link khác về site: {extra}")

    @staticmethod
    def _scenario(plan: PlanRow) -> str:
        return clean_space(f"{plan.desc_before} {plan.keyword} {plan.desc_after}")

    @staticmethod
    def _context_ok(link: FoundLink, plan: PlanRow) -> bool | None:
        """Mo ta truoc phai nam ngay truoc anchor, mo ta sau ngay sau anchor (khop nguyen van)."""
        if not plan.desc_before and not plan.desc_after:
            return None
        ok = True
        if plan.desc_before:
            before, want = norm_key(link.context_before), norm_key(plan.desc_before)
            ok &= before == want or before.endswith(" " + want)
        if plan.desc_after:
            after, want = norm_key(link.context_after), norm_key(plan.desc_after)
            ok &= after == want or after.startswith(want + " ")
        return ok
