# -*- coding: utf-8 -*-
"""Cham muc do lien quan chu de (Topical Relevance) cua bai bao so voi chu de chien dich."""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import Config
from .extractor import PageInfo
from .textnorm import loose_key

REL_GOOD = "Khớp chủ đề"
REL_PART = "Liên quan một phần"
REL_NONE = "Không liên quan"
REL_TOXIC = "Chủ đề độc hại"
REL_UNKNOWN = "Không đủ nội dung để đánh giá"


@dataclass
class TopicResult:
    score: int = 0
    label: str = REL_UNKNOWN
    hits: list[str] = field(default_factory=list)      # tu khoa chu de tim thay
    toxic_hits: list[str] = field(default_factory=list)
    explain: str = ""


def _count(hay: str, needle: str) -> int:
    if not needle:
        return 0
    return f" {hay} ".count(f" {needle} ")


def score_topic(page: PageInfo, cfg: Config) -> TopicResult:
    head = loose_key(f"{page.title} {page.h1}")
    desc = loose_key(page.description)
    cat = loose_key(page.category)
    body = loose_key(page.body_text)

    if not head and len(body) < 200:
        return TopicResult(explain="Trang không có tiêu đề/nội dung đọc được")

    res = TopicResult()

    # ---- chu de doc hai: uu tien cao nhat
    for kw in cfg.topic_toxic:
        n_head = _count(head, kw)
        n_body = _count(body, kw)
        if n_head or n_body >= 3:
            res.toxic_hits.append(kw)
    if res.toxic_hits:
        res.score = 0
        res.label = REL_TOXIC
        res.toxic_hits = [cfg.topic_display(k) for k in res.toxic_hits]
        res.explain = "Bài chứa nội dung nhạy cảm: " + ", ".join(res.toxic_hits[:5])
        return res

    score = 0.0
    core_head = [k for k in cfg.topic_core if _count(head, k)]
    rel_head = [k for k in cfg.topic_related if _count(head, k)]
    if core_head:
        score += 45
    elif rel_head:
        score += 40

    core_desc = [k for k in cfg.topic_core if _count(desc, k)]
    rel_desc = [k for k in cfg.topic_related if _count(desc, k)]
    if core_desc:
        score += 8
    elif rel_desc:
        score += 5

    core_body_n = sum(_count(body, k) for k in cfg.topic_core)
    rel_body_n = sum(_count(body, k) for k in cfg.topic_related)
    score += min(35, core_body_n * 7)
    score += min(25, rel_body_n * 5)

    cat_hit = [k for k in cfg.topic_core + cfg.topic_related if _count(cat, k)]
    if cat_hit:
        score += 10

    hits: list[str] = []
    for k in cfg.topic_core + cfg.topic_related:
        if _count(head, k) or _count(body, k) or _count(desc, k):
            if k not in hits:
                hits.append(k)
    res.hits = [cfg.topic_display(k) for k in hits]
    res.score = int(max(0, min(100, round(score))))

    if res.score >= cfg.good_relevant:
        res.label = REL_GOOD
    elif res.score >= cfg.min_relevant:
        res.label = REL_PART
    else:
        res.label = REL_NONE

    where = []
    if core_head or rel_head:
        where.append("tiêu đề nhắc: " + ", ".join(cfg.topic_display(k) for k in (core_head or rel_head)[:3]))
    if core_body_n or rel_body_n:
        where.append(f"thân bài có {core_body_n} lần từ khóa lõi, {rel_body_n} lần từ khóa ngành")
    if cat_hit:
        where.append("chuyên mục cùng ngành")
    res.explain = "; ".join(where) if where else "Không thấy từ khóa chủ đề trong tiêu đề hay thân bài"
    return res
