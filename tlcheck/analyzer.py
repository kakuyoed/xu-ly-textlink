# -*- coding: utf-8 -*-
"""Ra soat tung link bao: tai trang -> tim link -> so voi ke hoach -> ghi nhan van de."""
from __future__ import annotations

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
from .textnorm import (clean_space, contains_phrase, loose_key, registrable_domain,
                       similarity, url_key, word_count)
from .topical import REL_NONE, REL_PART, REL_TOXIC, REL_UNKNOWN, TopicResult, score_topic

# muc do nghiem trong
SEV_REMOVE = "GỠ"        # link hong / doc hai -> go (va bu neu thieu)
SEV_MISSING = "THIẾU"    # bao co nhung thuc te khong co link
SEV_FIX = "SỬA"          # giu bai, sua lai link
SEV_WARN = "LƯU Ý"       # khong bat buoc xu ly
SEV_INFO = "THÔNG TIN"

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
    context_status: str = AN_NA
    natural: str = AN_NA
    natural_notes: list[str] = field(default_factory=list)
    duplicate_of: str = ""
    issues: list[Issue] = field(default_factory=list)
    quality: int = 0
    grade: str = ""
    action: str = ""
    action_detail: str = ""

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
    def must_remove(self) -> bool:
        return SEV_REMOVE in self.severities

    @property
    def missing(self) -> bool:
        return SEV_MISSING in self.severities

    @property
    def needs_fix(self) -> bool:
        return SEV_FIX in self.severities

    @property
    def counts_as_delivered(self) -> bool:
        """Link duoc tinh la 'da di' cho dong ke hoach (ke ca link can sua nho)."""
        return (self.link is not None and not self.must_remove and not self.missing
                and not self.duplicate_of)

    @property
    def issue_text(self) -> str:
        order = {SEV_REMOVE: 0, SEV_MISSING: 1, SEV_FIX: 2, SEV_WARN: 3, SEV_INFO: 4}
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
            if page is not None and fr.status == 200:
                self._pick_link(c, used.setdefault(r.article_url, set()))
                if fr.redirected_elsewhere:
                    if c.link is not None:
                        c.add("REDIRECT_MOVED", SEV_WARN,
                              f"URL đối tác gửi đã đổi địa chỉ (link vẫn còn) – cập nhật lại thành: {fr.final_url}")
                    else:
                        c.add("REDIRECTED", SEV_REMOVE,
                              f"URL đối tác gửi bị chuyển hướng sang trang khác và không còn link: {fr.final_url}")
                # bai bi day ve trang khac ma khong con link -> khong cham chu de tren trang do
                if not (fr.redirected_elsewhere and c.link is None):
                    c.topic = score_topic(page, self.cfg)
            self._match_plan(c)
            checks.append(c)

        # B3: cac kiem tra can goi mang them (index, pham vi lap, bam thu link dich)
        def enrich(c: LinkCheck) -> None:
            c.index = self.index_checker.check(c.row.article_url, c.fetch, c.page)
            if c.link is not None and c.page is not None:
                c.scope = self.scope_prober.probe(c.fetch.final_url or c.row.article_url,
                                                  c.page, c.link)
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
        return fr, page

    # ----------------------------------------------------------------- HTTP
    def _check_http(self, c: LinkCheck) -> None:
        fr = c.fetch
        if fr is not None and fr.status == 0 and fr.error.startswith("Redirect lòng vòng"):
            c.add("HTTP_DEAD", SEV_REMOVE, f"Không truy cập được bài báo ({fr.error})")
            return
        if fr is None or fr.status == 0:
            # khong nhan duoc phan hoi HTTP (bi ngat ket noi, het thoi gian, chan IP...):
            # chua du can cu ket luan bai da chet -> can mo tay de xac nhan
            c.add("HTTP_UNREACHABLE", SEV_WARN,
                  f"Công cụ không kết nối được tới bài báo ({fr.error if fr else 'không rõ lỗi'}) "
                  "– có thể báo chặn công cụ, cần mở tay để xác nhận")
            return
        if fr.status in (404, 410):
            c.add("HTTP_404", SEV_REMOVE, f"Bài báo trả mã {fr.status} (không còn tồn tại)")
        elif fr.status in (401, 403):
            # nhieu bao chan bot -> khong ket luan la link chet
            c.add("HTTP_BLOCKED", SEV_WARN,
                  f"Trang trả mã {fr.status} với công cụ (có thể chặn bot) – cần mở tay để xác nhận")
        elif fr.status >= 500:
            c.add("HTTP_5XX", SEV_REMOVE, f"Máy chủ báo lỗi {fr.status}")
        elif fr.status != 200:
            c.add("HTTP_OTHER", SEV_REMOVE, f"Bài báo trả mã {fr.status}")

        if fr.redirect_count >= 2:
            c.add("REDIRECT_CHAIN", SEV_WARN,
                  f"Chuỗi chuyển hướng {fr.redirect_count} bước ({fr.chain_text})")
        if c.page is not None and c.page.soft_404:
            c.add("SOFT_404", SEV_REMOVE,
                  "Trang trả mã 200 nhưng nội dung là trang báo lỗi/không tìm thấy (soft 404)")
        if c.page is not None and c.page.meta_refresh:
            c.add("META_REFRESH", SEV_WARN, f"Trang có meta refresh: {c.page.meta_refresh[:80]}")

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
        assert c.link is not None
        res = self.fetcher.get(c.link.href)
        c.dest_status = res.status
        c.dest_final = res.final_url
        expected = c.plan.target_key if c.plan is not None else c.link.target_key
        if res.status == 0:
            c.dest_note = f"Không mở được link đích ({res.error})"
        elif res.status != 200:
            c.dest_note = f"Link đích trả mã {res.status}"
        elif url_key(res.final_url) != expected:
            c.dest_note = f"Bấm vào link thì dẫn tới: {res.final_url}"
        else:
            c.dest_note = "Bấm vào dẫn đúng trang đích, mã 200"

    # ---------------------------------------------------------- nhan dinh
    def _judge(self, c: LinkCheck) -> None:
        page, link, plan = c.page, c.link, c.plan
        fetched_ok = c.fetch is not None and c.fetch.status == 200

        if c.duplicate_of:
            c.add("DUPLICATE", SEV_WARN,
                  f"Dòng trùng lặp với STT {c.duplicate_of} (cùng link báo, cùng anchor) – chỉ tính 1 lần")

        # ---- khong tim thay link
        if fetched_ok and link is None and not c.has("REDIRECTED", "SOFT_404"):
            if page is not None and page.target_mentioned_in_source:
                c.add("NO_LINK_JS", SEV_WARN,
                      "Không thấy thẻ <a> trỏ về domain đích trong HTML, nhưng mã nguồn có nhắc "
                      "tên miền (có thể link chèn bằng JavaScript) – chạy lại với --render hoặc mở tay kiểm tra")
            else:
                c.add("NO_LINK", SEV_MISSING,
                      f"Không tìm thấy link nào trỏ về {self.cfg.target_domain} trên trang")

        # ---- index
        if c.index.status == IDX_BLOCKED:
            c.add("NOINDEX", SEV_REMOVE, f"Trang bị chặn index – {c.index.detail}")
        elif c.index.status == IDX_NO:
            c.add("NOT_INDEXED", SEV_REMOVE, f"Trang chưa được Google index – {c.index.detail}")
        if page is not None and page.canonical_mismatch and fetched_ok:
            c.add("CANONICAL", SEV_WARN,
                  f"Canonical trỏ sang URL khác ({page.canonical}) – Google có thể không index URL này")

        # ---- chu de
        if fetched_ok and page is not None and not c.has("REDIRECTED"):
            if c.topic.label == REL_TOXIC:
                c.add("TOPIC_TOXIC", SEV_REMOVE, f"Sai chủ đề nghiêm trọng – {c.topic.explain}")
            elif c.topic.label == REL_NONE:
                c.add("TOPIC_OFF", SEV_REMOVE,
                      f"Bài báo không liên quan chủ đề (điểm {c.topic.score}/100) – {c.topic.explain}")
            elif c.topic.label == REL_PART:
                c.add("TOPIC_PART", SEV_WARN,
                      f"Chủ đề chỉ liên quan một phần (điểm {c.topic.score}/100)")
            elif c.topic.label == REL_UNKNOWN:
                c.add("TOPIC_UNKNOWN", SEV_WARN, "Không đọc được nội dung bài để đánh giá chủ đề")
            if page.outbound_in_content > self.max_out:
                c.add("MANY_OUTBOUND", SEV_WARN,
                      f"Thân bài có {page.outbound_in_content} link dofollow ra {len(page.outbound_domains)} "
                      "site khác – dấu hiệu bài chuyên bán link")

        if link is None:
            return

        # ---- link an
        if link.hidden:
            c.add("HIDDEN", SEV_REMOVE, f"Link bị ẩn với người đọc ({link.hidden_reason}) – rủi ro spam cao")

        # ---- URL dich
        if c.anchor_status == AN_OFFPLAN:
            c.add("OFF_PLAN", SEV_FIX,
                  f"Link ngoài kế hoạch: anchor \"{link.anchor}\" → {link.target_url}")
        elif c.target_ok is False and plan is not None:
            c.add("WRONG_TARGET", SEV_FIX,
                  f"Sai URL đích: cần trỏ về {plan.target_url}, đang trỏ {link.target_url}")
        if link.via_redirect:
            c.add("VIA_REDIRECT", SEV_FIX,
                  f"Link đi qua trang trung gian ({link.href[:90]}) thay vì trỏ thẳng về trang đích")
        if c.dest_status and c.dest_status != 200:
            c.add("DEST_BROKEN", SEV_FIX,
                  f"Bấm vào link thì trang đích trả mã {c.dest_status} – kiểm tra lại URL đích")
        elif c.dest_status == 200 and c.target_ok and plan is not None \
                and url_key(c.dest_final) != plan.target_key:
            c.add("DEST_REDIRECT", SEV_WARN,
                  f"Trang đích tự chuyển hướng sang {c.dest_final} (kiểm tra phía website mình)")

        # ---- anchor
        if plan is not None and c.anchor_status == AN_WRONG:
            c.add("WRONG_ANCHOR", SEV_FIX,
                  f"Sai anchor: thỏa thuận \"{plan.keyword}\", thực tế \"{link.anchor}\"")
        elif plan is not None and c.anchor_status == AN_PARTIAL and c.target_ok:
            c.add("ANCHOR_PARTIAL", SEV_WARN,
                  f"Anchor lệch nhẹ so với thỏa thuận: \"{plan.keyword}\" → \"{link.anchor}\" "
                  f"(giống {round(c.anchor_sim * 100)}%)")
        if c.row.anchor_hint and c.report_sim < self.th_part:
            c.add("REPORT_MISMATCH", SEV_WARN,
                  f"Anchor đối tác báo (\"{c.row.anchor_hint}\") khác anchor thực tế trên trang (\"{link.anchor}\")")

        # ---- rel
        if plan is not None and plan.dofollow and link.nofollow:
            why = "meta robots nofollow của cả trang" if (page and page.page_nofollow and
                                                           "nofollow" not in link.rel) else f"rel=\"{link.rel}\""
            c.add("NOFOLLOW", SEV_FIX, f"Kế hoạch là dofollow nhưng link đang nofollow ({why})")

        # ---- ngu canh truoc / sau
        self._judge_context(c)
        # ---- do tu nhien
        self._judge_natural(c)

        # ---- vi tri + pham vi lap
        if link.placement == PL_FOOTER:
            c.add("PLACE_FOOTER", SEV_WARN, "Link đặt ở footer – giá trị thấp, dễ bị coi là link mua")
        elif link.placement == PL_HEADER:
            c.add("PLACE_HEADER", SEV_WARN, "Link đặt ở header/menu")
        if c.scope.replicated:
            c.add("REPLICATED", SEV_WARN,
                  f"{c.scope.label}: {c.scope.detail} – cùng một anchor lặp trên nhiều trang")
        if not link.in_article and link.block_links_out >= 6:
            c.add("LINK_BLOCK", SEV_WARN,
                  f"Link nằm trong khối có {link.block_links_out} link ra ngoài (khối bán textlink)")
        if c.other_links:
            extra = "; ".join(f"\"{l.anchor}\" → {l.target_url}" for l in c.other_links[:4])
            c.add("OTHER_LINKS", SEV_INFO,
                  f"Trang còn {len(c.other_links)} link khác về {self.cfg.target_domain}: {extra}")

    def _judge_context(self, c: LinkCheck) -> None:
        link, plan = c.link, c.plan
        if link is None or plan is None:
            return
        if not plan.desc_before and not plan.desc_after:
            c.context_status = "Kế hoạch không yêu cầu mô tả"
            return
        bad: list[str] = []
        if plan.desc_before:
            tail = " ".join(loose_key(link.context_before).split()[-(word_count(plan.desc_before) + 2):])
            ok = contains_phrase(tail, plan.desc_before) or \
                similarity(" ".join(tail.split()[-word_count(plan.desc_before):]), plan.desc_before) >= self.th_ctx
            # truong hop doi tac gan link ca cum "mo ta truoc + tu khoa"
            if not ok and contains_phrase(link.anchor, plan.desc_before):
                ok = True
            if not ok:
                bad.append(f"mô tả trước cần \"{plan.desc_before}\", thực tế \"…{link.context_before[-60:]}\"")
        if plan.desc_after:
            head = " ".join(loose_key(link.context_after).split()[: word_count(plan.desc_after) + 2])
            ok = contains_phrase(head, plan.desc_after) or \
                similarity(" ".join(head.split()[: word_count(plan.desc_after)]), plan.desc_after) >= self.th_ctx
            if not ok and contains_phrase(link.anchor, plan.desc_after):
                ok = True
            if not ok:
                bad.append(f"mô tả sau cần \"{plan.desc_after}\", thực tế \"{link.context_after[:60]}…\"")
        if bad:
            c.context_status = "Lệch kịch bản"
            c.add("CONTEXT_OFF", SEV_WARN, "Ngữ cảnh quanh link không đúng kịch bản: " + "; ".join(bad))
        else:
            c.context_status = "Đúng kịch bản"

    def _judge_natural(self, c: LinkCheck) -> None:
        link = c.link
        if link is None:
            return
        notes: list[str] = []
        a = clean_space(link.anchor)
        if link.is_image:
            notes.append("link gắn trên ảnh, không phải chữ")
        if not a:
            notes.append("anchor rỗng")
        if re.match(r"^(https?://|www\.)", a, re.I):
            notes.append("anchor là URL trần")
        if word_count(a) > self.max_words:
            notes.append(f"anchor dài {word_count(a)} từ")
        letters = [ch for ch in a if ch.isalpha()]
        if len(letters) >= 8 and all(ch.isupper() for ch in letters):
            notes.append("anchor viết hoa toàn bộ")
        if c.repeat_on_page >= 2:
            notes.append(f"cùng anchor + link lặp {c.repeat_on_page} lần trên trang")

        if link.placement == PL_IN_TEXT:
            base = "Tự nhiên – nằm trong câu văn"
        elif link.placement == PL_IN_LINE:
            base = "Kém tự nhiên – chèn thành dòng riêng trong bài"
        elif link.placement == PL_IN_BOX:
            base = "Dạng khối trong bài"
        else:
            base = "Dạng khối textlink (không có câu văn bao quanh)"
        c.natural_notes = notes
        c.natural = base + (" | " + "; ".join(notes) if notes else "")
        if notes:
            c.add("UNNATURAL", SEV_WARN, "Anchor chưa tự nhiên: " + "; ".join(notes))
