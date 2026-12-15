# -*- coding: utf-8 -*-
"""Boc tach trang bao: thong tin trang, vung noi dung chinh, cac link tro ve domain dich
(anchor, rel, vi tri dat, ngu canh truoc/sau, link an...)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from .config import Config
from .textnorm import clean_space, loose_key, registrable_domain, url_key

# --------------------------------------------------------------------------- #
#  Hang so nhan dien
# --------------------------------------------------------------------------- #
CONTENT_SELECTORS = [
    '[itemprop="articleBody"]', ".fck_detail", ".detail-content", ".article-content",
    ".article__body", ".article-body", ".entry-content", ".post-content", ".td-post-content",
    ".content-detail", ".detail__content", ".cms-body", ".singular-content",
    ".the-article-body", ".news-content", ".contentdetail", "#content_detail",
    "#article-body", ".article__content", ".content_detail", ".detail-body",
    ".post_content", ".noidung", ".main-content-body", ".knc-content", ".dt-news__content",
    ".content-news", ".detail_content", ".article-detail", ".baiviet-content", ".c-news-detail",
    ".e-magazine__body", "#divNewsContent", ".box-content-detail", ".newsFeature__body",
]

PL_IN_TEXT = "Trong bài (chèn trong câu)"
PL_IN_LINE = "Trong bài (dòng riêng)"
PL_IN_BOX = "Trong bài (khối liên quan/QC)"
PL_SIDEBAR = "Sidebar"
PL_FOOTER = "Footer"
PL_HEADER = "Header/Menu"
PL_BOX = "Khối chuyên mục/tin liên quan"
PL_ADS = "Khối quảng cáo/textlink"
PL_OTHER = "Ngoài bài (chưa rõ khối)"

IN_ARTICLE = {PL_IN_TEXT, PL_IN_LINE}

_FOOTER_TOK = {"footer", "ftr", "foot", "bottom", "copyright", "siteinfo"}
_SIDEBAR_TOK = {"sidebar", "aside", "widget", "widgets", "rightbar", "rightcol", "colright",
                "sticky", "sidebars", "rail"}
_SIDEBAR_SUB = ("col-right", "right-col", "box-right", "right-box", "main-right", "right-side",
                "side-bar", "cot-phai", "right-column", "column-right", "col-300", "right-content",
                "content-right", "l-sidebar", "r-sidebar")
_NAV_TOK = {"nav", "navbar", "navigation", "menu", "header", "topbar", "breadcrumb",
            "breadcrumbs", "megamenu"}
_RELATED_SUB = ("related", "lien-quan", "lienquan", "tin-khac", "doc-them", "docthem",
                "cung-chuyen-muc", "most-read", "xem-nhieu", "tin-moi", "latest", "popular",
                "chuyen-muc", "category", "tag-list", "tags", "other-news", "tin-noi-bat",
                "read-more", "xem-them", "box-news", "timeline")
_ADS_TOK = {"ads", "ad", "adv", "advertising", "advertisement", "banner", "sponsor",
            "sponsored", "partner", "partners", "textlink", "textlinks", "qc", "pr"}
_ADS_SUB = ("text-link", "quang-cao", "quangcao", "doi-tac", "lien-ket", "lienket", "tai-tro",
            "link-hay", "linkhay", "thong-tin-doanh-nghiep", "tin-doanh-nghiep")
_HIDDEN_TOK = {"hidden", "hide", "d-none", "sr-only", "visually-hidden", "invisible",
               "screen-reader-text"}
_HIDDEN_STYLE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(px|em|pt|%)?\s*(;|$)"
    r"|text-indent\s*:\s*-\d{3,}|(left|top)\s*:\s*-\d{3,}|opacity\s*:\s*0(\.0+)?\s*(;|$)"
    r"|height\s*:\s*0(px)?\s*(;|$)|width\s*:\s*0(px)?\s*(;|$)",
    re.I,
)
_INLINE_FMT = {"strong", "em", "b", "i", "u", "font", "mark", "small", "sup", "sub"}
_BLOCK_TAGS = {"p", "li", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote",
               "figcaption", "dd", "dt", "caption"}
_SOCIAL = {"facebook.com", "twitter.com", "x.com", "youtube.com", "zalo.me", "google.com",
           "instagram.com", "tiktok.com", "linkedin.com", "pinterest.com", "t.me",
           "apple.com", "messenger.com", "whatsapp.com", "youtu.be", "goo.gl", "bit.ly"}
_SOFT404 = ("404", "khong tim thay", "not found", "trang khong ton tai", "bai viet khong ton tai",
            "noi dung khong ton tai", "page not found", "da bi xoa", "khong con ton tai")
_SPONSOR_MARK = ("tai tro", "quang cao", "thong tin doanh nghiep", "bai pr", "advertorial",
                 "sponsored", "tin tai tro", "doi tac")


# --------------------------------------------------------------------------- #
#  Cau truc ket qua
# --------------------------------------------------------------------------- #
@dataclass
class FoundLink:
    href: str = ""                 # URL tuyet doi nhu ghi tren trang
    target_url: str = ""           # URL dich (neu link qua trung gian thi la URL boc ra)
    anchor: str = ""
    is_image: bool = False
    rel: str = ""
    nofollow: bool = False
    new_tab: bool = False
    via_redirect: bool = False     # link di qua trang trung gian cua bao
    hidden: bool = False
    hidden_reason: str = ""
    placement: str = PL_OTHER
    placement_path: str = ""       # duong dan CSS de doi chieu khi can
    context_before: str = ""
    context_after: str = ""
    block_links_out: int = 0       # so link ra ngoai trong cung khoi (nhan dien khoi ban link)

    @property
    def target_key(self) -> str:
        return url_key(self.target_url or self.href)

    @property
    def in_article(self) -> bool:
        return self.placement in IN_ARTICLE

    @property
    def sentence(self) -> str:
        return clean_space(f"{self.context_before} [{self.anchor}] {self.context_after}")


@dataclass
class PageInfo:
    url: str = ""
    title: str = ""
    h1: str = ""
    description: str = ""
    canonical: str = ""
    canonical_mismatch: bool = False
    meta_robots: str = ""
    noindex: bool = False
    page_nofollow: bool = False
    meta_refresh: str = ""
    category: str = ""
    category_url: str = ""
    published: str = ""
    body_text: str = ""
    word_count: int = 0
    content_found: bool = False
    soft_404: bool = False
    sponsored_marker: str = ""
    outbound_in_content: int = 0           # so link dofollow ra site khac trong than bai
    outbound_domains: list[str] = field(default_factory=list)
    target_links: list[FoundLink] = field(default_factory=list)
    target_mentioned_in_source: bool = False   # co chuoi domain dich trong ma nguon
    internal_samples: list[str] = field(default_factory=list)  # vai link bai khac cung site


# --------------------------------------------------------------------------- #
#  Tien ich
# --------------------------------------------------------------------------- #
def _sig(tag: Tag) -> str:
    """Chu ky 'tag#id.class' viet thuong."""
    cid = tag.get("id") or ""
    cls = " ".join(tag.get("class") or [])
    return f"{tag.name} {cid} {cls}".lower()


def _tokens(sig: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", sig) if t}


def _css_step(tag: Tag) -> str:
    s = tag.name
    if tag.get("id"):
        s += f"#{tag.get('id')}"
    cls = tag.get("class") or []
    if cls:
        s += "." + ".".join(cls[:2])
    return s


def _css_path(tag: Tag, depth: int = 4) -> str:
    steps: list[str] = []
    cur: Tag | None = tag.parent if isinstance(tag.parent, Tag) else None
    while cur is not None and cur.name not in ("html", "[document]") and len(steps) < depth:
        if cur.name != "body":
            steps.append(_css_step(cur))
        cur = cur.parent if isinstance(cur.parent, Tag) else None
    return " > ".join(reversed(steps))


def _text(tag: Tag | None) -> str:
    return clean_space(tag.get_text(" ", strip=True)) if tag else ""


def _meta(soup: BeautifulSoup, *names: str) -> str:
    for n in names:
        el = soup.find("meta", attrs={"name": re.compile(f"^{re.escape(n)}$", re.I)}) or \
             soup.find("meta", attrs={"property": re.compile(f"^{re.escape(n)}$", re.I)})
        if el and el.get("content"):
            return clean_space(el["content"])
    return ""


def _find_content_root(soup: BeautifulSoup) -> Tag | None:
    """Tim vung than bai: uu tien selector quen thuoc, khong co thi chon khoi nhieu chu trong <p> nhat."""
    best: Tag | None = None
    best_len = 0
    for sel in CONTENT_SELECTORS:
        try:
            for el in soup.select(sel):
                n = len(_text(el))
                if n > best_len:
                    best, best_len = el, n
        except Exception:
            continue
    if best is not None and best_len >= 200:
        return best

    scores: dict[int, float] = {}
    nodes: dict[int, Tag] = {}
    for p in soup.find_all("p"):
        n = len(_text(p))
        if n < 40:
            continue
        par = p.parent
        if not isinstance(par, Tag) or par.name in ("body", "html", "[document]"):
            continue
        scores[id(par)] = scores.get(id(par), 0) + n
        nodes[id(par)] = par
        gp = par.parent
        if isinstance(gp, Tag) and gp.name not in ("body", "html", "[document]"):
            scores[id(gp)] = scores.get(id(gp), 0) + n * 0.5
            nodes[id(gp)] = gp
    if not scores:
        return soup.find("article") or best
    top = max(scores, key=lambda k: scores[k])
    return nodes[top] if scores[top] >= 200 else (soup.find("article") or best)


def _classify_outside(a: Tag) -> str:
    """Link nam ngoai than bai: do nguoc len to tien de xac dinh khoi."""
    cur = a.parent
    ads_seen = False
    related_seen = False
    while isinstance(cur, Tag) and cur.name not in ("body", "html", "[document]"):
        sig = _sig(cur)
        toks = _tokens(sig)
        dashed = sig.replace("_", "-")
        if cur.name == "footer" or toks & _FOOTER_TOK:
            return PL_FOOTER
        if cur.name == "aside" or toks & _SIDEBAR_TOK or any(s in dashed for s in _SIDEBAR_SUB):
            return PL_SIDEBAR
        if cur.name in ("nav", "header") or toks & _NAV_TOK:
            return PL_HEADER
        if toks & _ADS_TOK or any(s in dashed for s in _ADS_SUB):
            ads_seen = True
        if any(s in dashed for s in _RELATED_SUB):
            related_seen = True
        cur = cur.parent
    if ads_seen:
        return PL_ADS
    if related_seen:
        return PL_BOX
    return PL_OTHER


def _classify_inside(a: Tag, root: Tag, before: str, after: str) -> str:
    """Link nam trong than bai: phan biet chen trong cau / dong rieng / khoi QC long trong bai."""
    cur = a.parent
    while isinstance(cur, Tag) and cur is not root:
        sig = _sig(cur)
        toks = _tokens(sig)
        dashed = sig.replace("_", "-")
        if (toks & _ADS_TOK or any(s in dashed for s in _ADS_SUB)
                or any(s in dashed for s in _RELATED_SUB)
                or cur.name == "aside" or toks & _SIDEBAR_TOK):
            return PL_IN_BOX
        cur = cur.parent
    words_around = len(before.split()) + len(after.split())
    return PL_IN_TEXT if words_around >= 4 else PL_IN_LINE


_RESPONSIVE_SHOW = re.compile(
    r"^(sm|md|lg|xl|2xl|tablet|desktop|laptop):(block|flex|grid|inline|inline-block|inline-flex|table|contents|visible)$"
    r"|^d-(sm|md|lg|xl|xxl)-(block|flex|grid|inline|inline-block|inline-flex|table)$"
    r"|^(visible|show)-(sm|md|lg|xl)(-\w+)?$")


def _responsive_show(cls: set[str]) -> bool:
    """Class an kem class hien lai o man hinh lon hon (Tailwind/Bootstrap) -> khong phai link an."""
    return any(_RESPONSIVE_SHOW.match(c) for c in cls)


def _hidden(a: Tag) -> tuple[bool, str]:
    cur: Tag | None = a
    depth = 0
    while isinstance(cur, Tag) and cur.name not in ("body", "html", "[document]") and depth < 8:
        style = cur.get("style") or ""
        if style and _HIDDEN_STYLE.search(style):
            return True, f"style=\"{clean_space(style)[:60]}\" tại <{cur.name}>"
        if cur.has_attr("hidden"):
            return True, f"thuộc tính hidden tại <{cur.name}>"
        cls = {c.lower() for c in (cur.get("class") or [])}
        hit = cls & _HIDDEN_TOK
        if hit and _responsive_show(cls):
            hit = set()  # vd "hidden md:flex", "d-none d-lg-block": chi an tren man hinh nho
        if hit:
            return True, f"class \"{sorted(hit)[0]}\" tại <{cur.name}>"
        cur = cur.parent if isinstance(cur.parent, Tag) else None
        depth += 1
    return False, ""


def _context(a: Tag, limit_words: int = 14) -> tuple[str, str]:
    """Lay doan chu ngay truoc va ngay sau the <a> trong cung khoi van ban."""
    block: Tag | None = None
    cur = a.parent
    while isinstance(cur, Tag) and cur.name not in ("body", "html", "[document]"):
        if cur.name in _BLOCK_TAGS:
            block = cur
            break
        plain_span = cur.name == "span" and not (cur.get("id") or cur.get("class") or cur.get("style"))
        if cur.name not in _INLINE_FMT and not plain_span:
            # "muc trong danh sach link": cha co >= 2 con cung the, moi con chua 1 link
            # (vd khoi textlink <div><span id=..><a>..</a></span><span id=..>Chon <a>..</a> phu hop</span></div>)
            par = cur.parent
            if isinstance(par, Tag):
                sibs = [x for x in par.find_all(cur.name, recursive=False) if x.find("a") is not None]
                if len(sibs) >= 2:
                    block = cur
                    break
            if cur.name in ("div", "section") and len(_text(cur)) <= 500:
                block = cur
                break
        cur = cur.parent
    if block is None:
        block = a.parent if isinstance(a.parent, Tag) else None
    if block is None:
        return "", ""

    before: list[str] = []
    after: list[str] = []
    seen = False
    for node in block.descendants:
        if node is a:
            seen = True
            continue
        if isinstance(node, NavigableString):
            if any(par is a for par in node.parents):
                continue
            if node.parent is not None and getattr(node.parent, "name", "") in ("script", "style"):
                continue
            (after if seen else before).append(str(node))
    b = clean_space(" ".join(before)).split()
    f = clean_space(" ".join(after)).split()
    return " ".join(b[-limit_words:]), " ".join(f[:limit_words])


def _unwrap_redirect(href: str, cfg: Config) -> str:
    """Neu link di qua trang trung gian (out.php?url=https://dich...), boc lay URL dich."""
    dec = unquote(unquote(href))
    for dom in cfg.target_domains:
        m = re.search(r"(https?://(?:www\.)?" + re.escape(dom) + r"[^\s\"'<>&]*)", dec, re.I)
        if m:
            return m.group(1)
    return ""


# --------------------------------------------------------------------------- #
#  Ham chinh
# --------------------------------------------------------------------------- #
def parse_page(content: bytes, page_url: str, cfg: Config) -> PageInfo:
    info = PageInfo(url=page_url)
    if not content:
        return info
    try:
        soup = BeautifulSoup(content, "lxml")
    except Exception:
        soup = BeautifulSoup(content, "html.parser")

    raw_lower = content[:3_000_000].decode("utf-8", errors="ignore").lower()
    info.target_mentioned_in_source = any(d in raw_lower for d in cfg.target_domains)

    # ------------------------------------------------------------ meta ---
    info.title = clean_space(soup.title.get_text()) if soup.title else ""
    info.title = info.title or _meta(soup, "og:title")
    info.h1 = _text(soup.find("h1"))
    info.description = _meta(soup, "description", "og:description")
    info.published = _meta(soup, "article:published_time", "pubdate", "datePublished")[:19]

    can = soup.find("link", rel=lambda v: v and "canonical" in (v if isinstance(v, list) else [v]))
    if can and can.get("href"):
        info.canonical = urljoin(page_url, can["href"].strip())
        info.canonical_mismatch = url_key(info.canonical) != url_key(page_url)

    robots = " ".join(filter(None, [_meta(soup, "robots"), _meta(soup, "googlebot")])).lower()
    info.meta_robots = robots
    info.noindex = "noindex" in robots or "none" in re.split(r"[\s,]+", robots)
    info.page_nofollow = "nofollow" in robots or "none" in re.split(r"[\s,]+", robots)

    refresh = soup.find("meta", attrs={"http-equiv": re.compile("^refresh$", re.I)})
    if refresh and refresh.get("content"):
        info.meta_refresh = clean_space(refresh["content"])

    # ------------------------------------------------------- chuyen muc ---
    crumb = soup.select_one(
        '[itemtype*="BreadcrumbList"], .breadcrumb, .breadcrumbs, #breadcrumb, .bread-crumb, '
        '.crumb, nav[aria-label*="readcrumb"]'
    )
    section = _meta(soup, "article:section")
    if crumb:
        parts = [clean_space(x.get_text(" ", strip=True)) for x in crumb.find_all("a")]
        parts = [p for p in parts if p and loose_key(p) not in ("trang chu", "home", "")]
        info.category = " › ".join(parts[:4])
        links = [x for x in crumb.find_all("a", href=True)
                 if loose_key(x.get_text()) not in ("trang chu", "home", "")]
        if links:
            info.category_url = urljoin(page_url, links[-1]["href"])
    if not info.category and section:
        info.category = section

    # ---------------------------------------------------------- than bai ---
    for junk in soup(["script", "style", "noscript", "template", "svg"]):
        junk.decompose()
    root = _find_content_root(soup)
    info.content_found = root is not None
    body_source = root if root is not None else soup.body
    info.body_text = _text(body_source)[:20000] if body_source else ""
    info.word_count = len(info.body_text.split())

    head_key = loose_key(f"{info.title} {info.h1}")
    if any(s in head_key for s in _SOFT404) and info.word_count < 250:
        info.soft_404 = True

    top_key = loose_key(f"{info.title} {info.category} {info.body_text[:400]}")
    for mk in _SPONSOR_MARK:
        if f" {mk} " in f" {top_key} ":
            info.sponsored_marker = mk
            break

    page_dom = registrable_domain(page_url)

    # ---------------------------------------- link ra ngoai trong than bai ---
    if root is not None:
        doms: list[str] = []
        for a in root.find_all("a", href=True):
            href = urljoin(page_url, a["href"].strip())
            if not href.lower().startswith(("http://", "https://")):
                continue
            d = registrable_domain(href)
            if not d or d == page_dom or d in _SOCIAL or d in cfg.target_domains:
                continue
            rel = " ".join(a.get("rel") or []).lower()
            if "nofollow" in rel or "sponsored" in rel or "ugc" in rel:
                continue
            doms.append(d)
        info.outbound_in_content = len(doms)
        info.outbound_domains = sorted(set(doms))

    # ------------------------------------------------- link ve domain dich ---
    root_ids = set()
    if root is not None:
        root_ids = {id(x) for x in root.find_all("a")}

    for a in soup.find_all("a", href=True):
        raw_href = a["href"].strip()
        if not raw_href or raw_href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        href = urljoin(page_url, raw_href)
        via = False
        target = ""
        if cfg.is_target(href):
            target = href
        else:
            unwrapped = _unwrap_redirect(href, cfg)
            if unwrapped:
                target, via = unwrapped, True
        if not target:
            continue

        anchor = _text(a)
        is_img = False
        if not anchor:
            img = a.find("img")
            if img is not None:
                anchor = clean_space(img.get("alt") or img.get("title") or "")
                is_img = True
        rel = " ".join(a.get("rel") or []).lower()
        nofollow = any(x in rel for x in ("nofollow", "sponsored", "ugc")) or info.page_nofollow
        hid, why = _hidden(a)
        before, after = _context(a)

        if id(a) in root_ids and root is not None:
            placement = _classify_inside(a, root, before, after)
        else:
            placement = _classify_outside(a)

        # dem so link ra ngoai trong cung khoi (ul/div gan nhat) -> nhan dien "khoi ban textlink"
        block_out = 0
        cont = a.find_parent(["ul", "ol", "div", "section", "aside", "footer", "table"])
        if cont is not None:
            for sib in cont.find_all("a", href=True):
                d = registrable_domain(urljoin(page_url, sib["href"]))
                if d and d != page_dom and d not in _SOCIAL:
                    block_out += 1

        info.target_links.append(FoundLink(
            href=href, target_url=target, anchor=anchor, is_image=is_img, rel=rel,
            nofollow=nofollow, new_tab=(a.get("target") or "").lower() == "_blank",
            via_redirect=via, hidden=hid, hidden_reason=why, placement=placement,
            placement_path=_css_path(a), context_before=before, context_after=after,
            block_links_out=block_out,
        ))

    # ---------------------------------- mau link noi bo (de do pham vi lap) ---
    seen: set[str] = set()
    page_key = url_key(page_url)
    cands: list[str] = []
    for a in soup.find_all("a", href=True):
        href = urljoin(page_url, a["href"].strip())
        if not href.lower().startswith(("http://", "https://")):
            continue
        if registrable_domain(href) != page_dom:
            continue
        k = url_key(href)
        path = urlsplit(href).path
        if k in seen or k == page_key or len(path) < 25:
            continue
        if not re.search(r"\d{3,}|\.html?$", path):      # co ve la bai viet
            continue
        seen.add(k)
        cands.append(href.split("#")[0])
    info.internal_samples = cands[:12]
    return info
