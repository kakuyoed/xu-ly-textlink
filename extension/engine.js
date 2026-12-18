/* Kiem tra textlink bao – loi kiem tra chay ngay trong trinh duyet.
 * Chuyen tu goi Python tlcheck (fetcher, extractor, topical, scope, indexing, analyzer, reconcile, report).
 * Khong phu thuoc giao dien: app.js goi TL.runJob(...) va nhan ket qua dang JSON. */
(function (G) {
"use strict";

/* ============================================================ van ban === */
const nfc = s => String(s ?? "").normalize("NFC");
function cleanSpace(t) {
  if (!t) return "";
  return String(t).replace(/\u00a0/g, " ").replace(/[\u200b\ufeff]/g, "").replace(/\s+/g, " ").trim();
}
function normKey(t) {
  return cleanSpace(nfc(t).toLowerCase().replace(/[^\p{L}\p{N}_\s]/gu, " "));
}
function stripAccents(t) {
  return nfc(t).replace(/đ/g, "d").replace(/Đ/g, "D").normalize("NFD").replace(/\p{Mn}/gu, "").normalize("NFC");
}
const looseKey = t => stripAccents(normKey(t));

/* difflib.SequenceMatcher(None, a, b).ratio() */
function seqRatio(a, b) {
  const la = a.length, lb = b.length;
  if (!la && !lb) return 1;
  const b2j = new Map();
  for (let i = 0; i < lb; i++) { const ch = b[i]; let l = b2j.get(ch); if (!l) { l = []; b2j.set(ch, l); } l.push(i); }
  if (lb >= 200) { const ntest = Math.floor(lb / 100) + 1; for (const [ch, l] of [...b2j]) if (l.length > ntest) b2j.delete(ch); }
  const longest = (alo, ahi, blo, bhi) => {
    let besti = alo, bestj = blo, bestsize = 0, j2len = new Map();
    for (let i = alo; i < ahi; i++) {
      const nj = new Map(), idx = b2j.get(a[i]);
      if (idx) for (const j of idx) {
        if (j < blo) continue;
        if (j >= bhi) break;
        const k = (j2len.get(j - 1) || 0) + 1;
        nj.set(j, k);
        if (k > bestsize) { besti = i - k + 1; bestj = j - k + 1; bestsize = k; }
      }
      j2len = nj;
    }
    while (besti > alo && bestj > blo && a[besti - 1] === b[bestj - 1]) { besti--; bestj--; bestsize++; }
    while (besti + bestsize < ahi && bestj + bestsize < bhi && a[besti + bestsize] === b[bestj + bestsize]) bestsize++;
    return [besti, bestj, bestsize];
  };
  let matches = 0;
  const queue = [[0, la, 0, lb]];
  while (queue.length) {
    const [alo, ahi, blo, bhi] = queue.pop();
    const [i, j, k] = longest(alo, ahi, blo, bhi);
    if (k) {
      matches += k;
      if (alo < i && blo < j) queue.push([alo, i, blo, j]);
      if (i + k < ahi && j + k < bhi) queue.push([i + k, ahi, j + k, bhi]);
    }
  }
  return (2 * matches) / (la + lb);
}
function similarity(a, b) {
  const ka = looseKey(a), kb = looseKey(b);
  if (!ka && !kb) return 1;
  if (!ka || !kb) return 0;
  if (ka === kb) return 1;
  return seqRatio(ka, kb);
}

/* ================================================================ URL === */
const TRACKING = ["utm_", "fbclid", "gclid", "msclkid", "ref", "src", "spm", "zarsrc"];
function safeDecode(s) { try { return decodeURIComponent(s); } catch { try { return decodeURI(s); } catch { return s; } } }
function quotePlus(s) {
  return encodeURIComponent(s).replace(/[!'()*]/g, c => "%" + c.charCodeAt(0).toString(16).toUpperCase()).replace(/%20/g, "+");
}
function parseUrl(u) { try { return new URL(u); } catch { return null; } }
function normUrl(url) {
  url = cleanSpace(url);
  if (!url) return "";
  if (url.startsWith("//")) url = "https:" + url;
  const p = parseUrl(url);
  if (!p) return url.toLowerCase();
  const scheme = p.protocol.replace(/:$/, "").toLowerCase() || "https";
  let host = p.hostname.toLowerCase();
  if (host.startsWith("www.")) host = host.slice(4);
  if (p.port && p.port !== "80" && p.port !== "443") host += ":" + p.port;
  let path = safeDecode(p.pathname || "/");
  if (path.length > 1) path = path.replace(/\/+$/, "") || "/";
  let query = "";
  if (p.search.length > 1) {
    const kept = [];
    for (const part of p.search.slice(1).split(/[&;]/)) {
      if (!part) continue;
      const eq = part.indexOf("=");
      const k = safeDecode((eq < 0 ? part : part.slice(0, eq)).replace(/\+/g, " "));
      const v = eq < 0 ? "" : safeDecode(part.slice(eq + 1).replace(/\+/g, " "));
      if (TRACKING.some(t => k.toLowerCase().startsWith(t))) continue;
      kept.push(quotePlus(k) + "=" + quotePlus(v));
    }
    query = kept.join("&");
  }
  return scheme + "://" + host + path + (query ? "?" + query : "");
}
const urlKey = url => normUrl(url).replace(/^https?:\/\//, "");
const SECOND_LEVEL = new Set(["com", "net", "org", "gov", "edu", "co", "ac", "biz", "info"]);
function registrableDomain(s) {
  s = cleanSpace(s);
  if (!s) return "";
  let host;
  if (s.includes("://")) { const p = parseUrl(s); host = p ? p.hostname : ""; }
  else host = s.split("/")[0];
  host = host.toLowerCase().replace(/^\.+|\.+$/g, "");
  if (host.startsWith("www.")) host = host.slice(4);
  const parts = host.split(".");
  if (parts.length <= 2) return host;
  if (parts.length >= 3 && SECOND_LEVEL.has(parts[parts.length - 2]) && parts[parts.length - 1].length <= 3) return parts.slice(-3).join(".");
  return parts.slice(-2).join(".");
}
function joinUrl(base, href) {
  try { return new URL(href, base).href; } catch { return ""; }
}
const isHttp = s => /^https?:\/\//i.test(s || "");

/* ============================================================ cau hinh === */
const DEFAULT_TIERS = {
  tier1: ["vnexpress.net", "tuoitre.vn", "thanhnien.vn", "dantri.com.vn", "vietnamnet.vn", "nld.com.vn", "laodong.vn", "tienphong.vn",
    "znews.vn", "zingnews.vn", "vtv.vn", "vov.vn", "vtcnews.vn", "cafef.vn", "cafebiz.vn", "vneconomy.vn", "baochinhphu.vn", "nhandan.vn",
    "sggp.org.vn", "plo.vn", "24h.com.vn", "soha.vn", "kenh14.vn", "danviet.vn", "baodautu.vn", "thesaigontimes.vn", "baogiaothong.vn",
    "suckhoedoisong.vn", "tapchitaichinh.vn"],
  tier2: ["1thegioi.vn", "congthuong.vn", "petrotimes.vn", "nangluongvietnam.vn", "kinhtemoitruong.vn", "moitruongvadothi.vn",
    "diendandoanhnghiep.vn", "nhipcaudautu.vn", "vietnamfinance.vn", "markettimes.vn", "baocantho.com.vn", "baovanhoa.vn", "baodansinh.vn",
    "nguoiduatin.vn", "doisongphapluat.com", "thuonghieucongluan.com.vn", "doanhnghiephoinhap.vn", "tapchicongthuong.vn", "vietnambiz.vn", "theleader.vn"],
  tier3: ["sohuutritue.net.vn", "doanhnghiepkinhtexanh.vn"],
};
const DEFAULT_TOXIC = ["cá độ", "casino", "nổ hũ", "lô đề", "game bài", "cá cược", "nhà cái", "kèo nhà cái", "vay tiền nhanh", "vay nóng",
  "sex", "phim 18", "thuốc tăng cường sinh lý"];
const DEFAULT_HTTP = {timeout: 25, retries: 2, workers: 8, delay: 0.4, noLinkRetryDelay: 2};

function makeConfig(c) {
  c = c || {};
  const target = registrableDomain(c.targetDomain || "");
  const extra = (c.extraTargetDomains || []).map(registrableDomain).filter(Boolean);
  const targets = [target, ...extra.filter(d => d !== target)].filter(Boolean);
  const words = list => (list || []).map(cleanSpace).filter(Boolean);
  const core = words(c.topicCore), related = words(c.topicRelated), toxic = words(c.topicToxic && c.topicToxic.length ? c.topicToxic : DEFAULT_TOXIC);
  const display = new Map();
  for (const k of [...core, ...related, ...toxic]) { const lk = looseKey(k); if (!display.has(lk)) display.set(lk, k); }
  const tiers = c.tiers || DEFAULT_TIERS;
  const tierOf = new Map();
  for (const [lvl, key] of [[1, "tier1"], [2, "tier2"], [3, "tier3"]]) for (const d of tiers[key] || []) { const rd = registrableDomain(d); if (rd && !tierOf.has(rd)) tierOf.set(rd, lvl); }
  const http = {...DEFAULT_HTTP, ...(c.http || {})};
  return {
    targetDomain: target, targetDomains: targets,
    isTarget: url => targets.includes(registrableDomain(url)),
    topicCore: core.map(looseKey), topicRelated: related.map(looseKey), topicToxic: toxic.map(looseKey),
    topicDisplay: k => display.get(k) || k,
    minRelevant: 40, goodRelevant: 65,
    tierOf: d => tierOf.get(registrableDomain(d)) || 3,
    tierLabel: d => { const lvl = tierOf.get(registrableDomain(d)); return lvl ? {1: "Tier 1 – Báo lớn", 2: "Tier 2 – Báo chuyên ngành/địa phương", 3: "Tier 3 – Trang tổng hợp/PR"}[lvl] : "Chưa phân loại"; },
    rules: {anchorExact: 0.97, anchorPartial: 0.85, contextMatch: 0.6, overTolerance: Math.max(0, parseInt(c.overTolerance ?? 3, 10) || 0),
      maxOutbound: 8, probePages: 3},
    http, checkScope: c.checkScope !== false, checkDest: c.checkDest !== false,
  };
}

/* ============================================================= tai trang === */
const sleep = ms => new Promise(r => setTimeout(r, ms));
function frRedirectedElsewhere(fr) { return !!fr.final_url && urlKey(fr.final_url) !== urlKey(fr.url); }
function frIsHtml(fr) { return !fr.content_type || /html/i.test(fr.content_type); }

function sniffCharset(ct, bytes) {
  let m = /charset\s*=\s*["']?([\w-]+)/i.exec(ct || "");
  if (m) return m[1];
  const head = new TextDecoder("latin1").decode(bytes.subarray(0, 4096));
  m = /<meta[^>]+charset\s*=\s*["']?([\w-]+)/i.exec(head);
  return m ? m[1] : "utf-8";
}
function decodeBody(buf, ct) {
  const bytes = new Uint8Array(buf);
  let cs = sniffCharset(ct, bytes).toLowerCase();
  if (cs === "utf8") cs = "utf-8";
  try { return new TextDecoder(cs).decode(bytes); } catch { return new TextDecoder("utf-8").decode(bytes); }
}

/* Tai that bang fetch cua trinh duyet. redirectLog (neu co) do app.js ghi tu chrome.webRequest de biet ma 301/302. */
function browserFetch(redirectLog) {
  return async (url, timeoutMs) => {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), timeoutMs);
    try {
      const resp = await fetch(url, {redirect: "follow", credentials: "omit", cache: "no-store", signal: ctl.signal,
        headers: {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.6"}});
      const ct = resp.headers.get("content-type") || "";
      let text = "";
      if (!ct || /html|xml|text/i.test(ct)) {
        const buf = await resp.arrayBuffer();
        text = decodeBody(buf.byteLength > 6e6 ? buf.slice(0, 6e6) : buf, ct);
      }
      const finalUrl = resp.url || url;
      const chain = [];
      if (resp.redirected) {
        let cur = parseUrl(url) ? new URL(url).href : url, guard = 0;
        while (redirectLog && redirectLog.has(cur) && guard++ < 12) { const r = redirectLog.get(cur); chain.push([r.code, cur]); cur = r.to; }
        if (!chain.length) chain.push(["3xx", url]);
      }
      chain.push([resp.status, finalUrl]);
      return {status: resp.status, final_url: finalUrl, chain, content: text, content_type: ct, x_robots: resp.headers.get("x-robots-tag") || ""};
    } catch (e) {
      if (e && e.name === "AbortError") return {status: 0, error: "Hết thời gian chờ phản hồi", retry: true};
      return {status: 0, error: "Không kết nối được (" + ((e && e.message) || "lỗi mạng") + ")", retry: true};
    } finally { clearTimeout(timer); }
  };
}

class Fetcher {
  constructor(cfg, opts) {
    this.timeout = cfg.http.timeout * 1000;
    this.retries = cfg.http.retries;
    this.delay = cfg.http.delay * 1000;
    this.impl = (opts && opts.fetchImpl) || browserFetch(opts && opts.redirectLog);
    this.signal = opts && opts.signal;
    this.cache = new Map();
    this.hostChain = new Map();
    this.hostLast = new Map();
  }
  async throttle(host) {
    const prev = this.hostChain.get(host) || Promise.resolve();
    let release;
    const mine = new Promise(r => (release = r));
    this.hostChain.set(host, prev.then(() => mine));
    await prev;
    const wait = this.delay - (performance.now() - (this.hostLast.get(host) || -1e9));
    if (wait > 0) await sleep(wait);
    this.hostLast.set(host, performance.now());
    release();
  }
  get(url, opts) {
    const useCache = !opts || opts.useCache !== false, key = url + ((opts && opts.variant) || "");
    if (useCache && this.cache.has(key)) return this.cache.get(key);
    const p = this._get(url, key);
    if (useCache) this.cache.set(key, p);
    return p;
  }
  async _get(url, key) {
    const host = (parseUrl(url) || {}).hostname || "";
    let last = "";
    for (let attempt = 0; attempt <= this.retries; attempt++) {
      if (this.signal && this.signal.aborted) throw new DOMException("Đã dừng", "AbortError");
      await this.throttle(host);
      const r = await this.impl(url, this.timeout, key);
      if (r.status === 0) {
        last = r.error || "Không tải được trang";
        if (r.retry && attempt < this.retries) { await sleep(1500 * (attempt + 1)); continue; }
        return {url, final_url: "", status: 0, chain: [], content: "", content_type: "", x_robots: "", error: last};
      }
      if ([429, 500, 502, 503, 504].includes(r.status) && attempt < this.retries) { last = "HTTP " + r.status; await sleep(1500 * (attempt + 1)); continue; }
      return {url, final_url: r.final_url || url, status: r.status, chain: r.chain || [[r.status, r.final_url || url]], content: r.content || "",
        content_type: r.content_type || "", x_robots: r.x_robots || "", error: ""};
    }
    return {url, final_url: "", status: 0, chain: [], content: "", content_type: "", x_robots: "", error: last || "Không tải được trang"};
  }
}
const frLite = fr => ({url: fr.url, final_url: fr.final_url, status: fr.status, chain: fr.chain, content_type: fr.content_type, x_robots: fr.x_robots, error: fr.error,
  challenge: !!fr.challenge});

/* ========================================================= boc tach trang === */
const CONTENT_SELECTORS = ['[itemprop="articleBody"]', ".fck_detail", ".detail-content", ".article-content", ".article__body", ".article-body",
  ".entry-content", ".post-content", ".td-post-content", ".content-detail", ".detail__content", ".cms-body", ".singular-content",
  ".the-article-body", ".news-content", ".contentdetail", "#content_detail", "#article-body", ".article__content", ".content_detail",
  ".detail-body", ".post_content", ".noidung", ".main-content-body", ".knc-content", ".dt-news__content", ".content-news", ".detail_content",
  ".article-detail", ".baiviet-content", ".c-news-detail", ".e-magazine__body", "#divNewsContent", ".box-content-detail", ".newsFeature__body"];
const PL_IN_TEXT = "Trong bài (chèn trong câu)", PL_IN_LINE = "Trong bài (dòng riêng)", PL_IN_BOX = "Trong bài (khối liên quan/QC)",
  PL_SIDEBAR = "Sidebar", PL_FOOTER = "Footer", PL_HEADER = "Header/Menu", PL_BOX = "Khối chuyên mục/tin liên quan",
  PL_ADS = "Khối quảng cáo/textlink", PL_OTHER = "Ngoài bài (chưa rõ khối)";
const IN_ARTICLE = new Set([PL_IN_TEXT, PL_IN_LINE]);
const FOOTER_TOK = new Set(["footer", "ftr", "foot", "bottom", "copyright", "siteinfo"]);
const SIDEBAR_TOK = new Set(["sidebar", "aside", "widget", "widgets", "rightbar", "rightcol", "colright", "sticky", "sidebars", "rail"]);
const SIDEBAR_SUB = ["col-right", "right-col", "box-right", "right-box", "main-right", "right-side", "side-bar", "cot-phai", "right-column",
  "column-right", "col-300", "right-content", "content-right", "l-sidebar", "r-sidebar"];
const NAV_TOK = new Set(["nav", "navbar", "navigation", "menu", "header", "topbar", "breadcrumb", "breadcrumbs", "megamenu"]);
const RELATED_SUB = ["related", "lien-quan", "lienquan", "tin-khac", "doc-them", "docthem", "cung-chuyen-muc", "most-read", "xem-nhieu",
  "tin-moi", "latest", "popular", "chuyen-muc", "category", "tag-list", "tags", "other-news", "tin-noi-bat", "read-more", "xem-them", "box-news", "timeline"];
const ADS_TOK = new Set(["ads", "ad", "adv", "advertising", "advertisement", "banner", "sponsor", "sponsored", "partner", "partners", "textlink", "textlinks", "qc", "pr"]);
const ADS_SUB = ["text-link", "quang-cao", "quangcao", "doi-tac", "lien-ket", "lienket", "tai-tro", "link-hay", "linkhay", "thong-tin-doanh-nghiep", "tin-doanh-nghiep"];
const HIDDEN_TOK = new Set(["hidden", "hide", "d-none", "sr-only", "visually-hidden", "invisible", "screen-reader-text"]);
const HIDDEN_STYLE = /display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(px|em|pt|%)?\s*(;|$)|text-indent\s*:\s*-\d{3,}|(left|top)\s*:\s*-\d{3,}|opacity\s*:\s*0(\.0+)?\s*(;|$)|height\s*:\s*0(px)?\s*(;|$)|width\s*:\s*0(px)?\s*(;|$)/i;
const INLINE_FMT = new Set(["strong", "em", "b", "i", "u", "font", "mark", "small", "sup", "sub"]);
const BLOCK_TAGS = new Set(["p", "li", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "figcaption", "dd", "dt", "caption"]);
const SOCIAL = new Set(["facebook.com", "twitter.com", "x.com", "youtube.com", "zalo.me", "google.com", "instagram.com", "tiktok.com", "linkedin.com",
  "pinterest.com", "t.me", "apple.com", "messenger.com", "whatsapp.com", "youtu.be", "goo.gl", "bit.ly"]);
const SOFT404 = ["404", "khong tim thay", "not found", "trang khong ton tai", "bai viet khong ton tai", "noi dung khong ton tai", "page not found",
  "da bi xoa", "khong con ton tai"];
const SPONSOR_MARK = ["tai tro", "quang cao", "thong tin doanh nghiep", "bai pr", "advertorial", "sponsored", "tin tai tro", "doi tac"];
const RESPONSIVE_SHOW = /^(sm|md|lg|xl|2xl|tablet|desktop|laptop):(block|flex|grid|inline|inline-block|inline-flex|table|contents|visible)$|^d-(sm|md|lg|xl|xxl)-(block|flex|grid|inline|inline-block|inline-flex|table)$|^(visible|show)-(sm|md|lg|xl)(-\w+)?$/;

const tagName = el => (el.localName || "").toLowerCase();
const isTop = el => !el || el.nodeType !== 1 || ["body", "html"].includes(tagName(el));
const classList = el => (el.getAttribute("class") || "").split(/\s+/).filter(Boolean);
const sig = el => `${tagName(el)} ${el.getAttribute("id") || ""} ${classList(el).join(" ")}`.toLowerCase();
const tokens = s => new Set(s.split(/[^a-z0-9]+/).filter(Boolean));
const anyIn = (set, toks) => { for (const t of toks) if (set.has(t)) return true; return false; };

/* BeautifulSoup get_text(" ", strip=True) + clean_space */
function textOf(node) {
  if (!node) return "";
  const doc = node.ownerDocument || node;
  const w = doc.createTreeWalker(node, 4 /* SHOW_TEXT */);
  const out = [];
  for (let t = w.nextNode(); t; t = w.nextNode()) { const v = t.nodeValue.trim(); if (v) out.push(v); }
  return cleanSpace(out.join(" "));
}
function metaOf(doc, ...names) {
  const metas = [...doc.querySelectorAll("meta")];
  for (const n of names) {
    const ln = n.toLowerCase();
    const el = metas.find(m => (m.getAttribute("name") || "").toLowerCase() === ln && m.getAttribute("content"))
      || metas.find(m => (m.getAttribute("property") || "").toLowerCase() === ln && m.getAttribute("content"));
    if (el) return cleanSpace(el.getAttribute("content"));
  }
  return "";
}
function findContentRoot(doc) {
  let best = null, bestLen = 0;
  for (const sel of CONTENT_SELECTORS) {
    let els;
    try { els = doc.querySelectorAll(sel); } catch { continue; }
    for (const el of els) { const n = textOf(el).length; if (n > bestLen) { best = el; bestLen = n; } }
  }
  if (best && bestLen >= 200) return best;
  const scores = new Map();
  for (const p of doc.querySelectorAll("p")) {
    const n = textOf(p).length;
    if (n < 40) continue;
    const par = p.parentElement;
    if (!par || isTop(par)) continue;
    scores.set(par, (scores.get(par) || 0) + n);
    const gp = par.parentElement;
    if (gp && !isTop(gp)) scores.set(gp, (scores.get(gp) || 0) + n * 0.5);
  }
  if (!scores.size) return doc.querySelector("article") || best;
  let top = null, topS = -1;
  for (const [el, s] of scores) if (s > topS) { top = el; topS = s; }
  return topS >= 200 ? top : (doc.querySelector("article") || best);
}
function classifyOutside(a) {
  let cur = a.parentElement, ads = false, related = false;
  while (cur && !isTop(cur)) {
    const s = sig(cur), toks = tokens(s), dashed = s.replace(/_/g, "-"), name = tagName(cur);
    if (name === "footer" || anyIn(FOOTER_TOK, toks)) return PL_FOOTER;
    if (name === "aside" || anyIn(SIDEBAR_TOK, toks) || SIDEBAR_SUB.some(x => dashed.includes(x))) return PL_SIDEBAR;
    if (name === "nav" || name === "header" || anyIn(NAV_TOK, toks)) return PL_HEADER;
    if (anyIn(ADS_TOK, toks) || ADS_SUB.some(x => dashed.includes(x))) ads = true;
    if (RELATED_SUB.some(x => dashed.includes(x))) related = true;
    cur = cur.parentElement;
  }
  return ads ? PL_ADS : related ? PL_BOX : PL_OTHER;
}
function classifyInside(a, root, before, after) {
  let cur = a.parentElement;
  while (cur && cur !== root && !isTop(cur)) {
    const s = sig(cur), toks = tokens(s), dashed = s.replace(/_/g, "-");
    if (anyIn(ADS_TOK, toks) || ADS_SUB.some(x => dashed.includes(x)) || RELATED_SUB.some(x => dashed.includes(x))
      || tagName(cur) === "aside" || anyIn(SIDEBAR_TOK, toks)) return PL_IN_BOX;
    cur = cur.parentElement;
  }
  const n = (before ? before.split(" ").length : 0) + (after ? after.split(" ").length : 0);
  return n >= 4 ? PL_IN_TEXT : PL_IN_LINE;
}
function hiddenOf(a) {
  let cur = a, depth = 0;
  while (cur && !isTop(cur) && depth < 8) {
    const style = cur.getAttribute("style") || "";
    if (style && HIDDEN_STYLE.test(style)) return [true, `style="${cleanSpace(style).slice(0, 60)}" tại <${tagName(cur)}>`];
    if (cur.hasAttribute("hidden")) return [true, `thuộc tính hidden tại <${tagName(cur)}>`];
    const cls = new Set(classList(cur).map(c => c.toLowerCase()));
    let hit = [...cls].filter(c => HIDDEN_TOK.has(c)).sort();
    if (hit.length && [...cls].some(c => RESPONSIVE_SHOW.test(c))) hit = [];
    if (hit.length) return [true, `class "${hit[0]}" tại <${tagName(cur)}>`];
    cur = cur.parentElement; depth++;
  }
  return [false, ""];
}
function contextOf(a, limit) {
  limit = limit || 14;
  let block = null, cur = a.parentElement;
  while (cur && !isTop(cur)) {
    const name = tagName(cur);
    if (BLOCK_TAGS.has(name)) { block = cur; break; }
    const plainSpan = name === "span" && !(cur.getAttribute("id") || cur.getAttribute("class") || cur.getAttribute("style"));
    if (!INLINE_FMT.has(name) && !plainSpan) {
      const par = cur.parentElement;
      if (par) {
        const sibs = [...par.children].filter(x => tagName(x) === name && x.querySelector("a"));
        if (sibs.length >= 2) { block = cur; break; }
      }
      if ((name === "div" || name === "section") && textOf(cur).length <= 500) { block = cur; break; }
    }
    cur = cur.parentElement;
  }
  if (!block) block = a.parentElement;
  if (!block) return ["", ""];
  const before = [], after = [];
  const w = block.ownerDocument.createTreeWalker(block, 4);
  for (let t = w.nextNode(); t; t = w.nextNode()) {
    if (a.contains(t)) continue;
    const pn = t.parentElement ? tagName(t.parentElement) : "";
    if (pn === "script" || pn === "style") continue;
    (a.compareDocumentPosition(t) & 4 /* FOLLOWING */ ? after : before).push(t.nodeValue);
  }
  const b = cleanSpace(before.join(" ")).split(" ").filter(Boolean), f = cleanSpace(after.join(" ")).split(" ").filter(Boolean);
  return [b.slice(-limit).join(" "), f.slice(0, limit).join(" ")];
}
function unwrapRedirect(href, cfg) {
  const dec = safeDecode(safeDecode(href));
  for (const dom of cfg.targetDomains) {
    const re = new RegExp("(https?://(?:www\\.)?" + dom.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "[^\\s\"'<>&]*)", "i");
    const m = re.exec(dec);
    if (m) return m[1];
  }
  return "";
}
/* Bo thuoc tinh onclick/onload... truoc khi phan tich: trang bao khong bao gio chay o day,
 * nhung Chrome van bao loi CSP cho tung thuoc tinh nay trong trang Loi cua extension. */
const TAG_RE = /<([a-z][^\s>\/]*)((?:\s+[^\s=>"'\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>"']+))?)*)(\s*\/?)>/gi;
const ATTR_RE = /(\s+)([^\s=>"'\/]+)(\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>"']+))?/g;
function parseHtml(html) {
  const safe = String(html || "").replace(TAG_RE, (m, name, attrs, end) =>
    /\son/i.test(attrs) ? "<" + name + attrs.replace(ATTR_RE, (a, sp, n) => (/^on/i.test(n) ? "" : a)) + end + ">" : m);
  return new DOMParser().parseFromString(safe, "text/html");
}
const relOf = el => (el.getAttribute("rel") || "").trim().split(/\s+/).filter(Boolean).join(" ").toLowerCase();

function parsePage(html, pageUrl, cfg) {
  const info = {url: pageUrl, title: "", h1: "", description: "", canonical: "", canonical_mismatch: false, meta_robots: "", noindex: false,
    page_nofollow: false, category: "", category_url: "", body_text: "", word_count: 0, content_found: false, soft_404: false, sponsored_marker: "",
    outbound_in_content: 0, target_links: [], target_mentioned_in_source: false, internal_samples: []};
  if (!html) return info;
  const doc = parseHtml(html);
  const rawLower = html.slice(0, 3000000).toLowerCase();
  info.target_mentioned_in_source = cfg.targetDomains.some(d => rawLower.includes(d));

  const t = doc.querySelector("title");
  info.title = t ? cleanSpace(t.textContent) : "";
  info.title = info.title || metaOf(doc, "og:title");
  info.h1 = textOf(doc.querySelector("h1"));
  info.description = metaOf(doc, "description", "og:description");
  const can = [...doc.querySelectorAll("link[rel]")].find(l => (l.getAttribute("rel") || "").toLowerCase().split(/\s+/).includes("canonical") && l.getAttribute("href"));
  if (can) { info.canonical = joinUrl(pageUrl, can.getAttribute("href").trim()); info.canonical_mismatch = urlKey(info.canonical) !== urlKey(pageUrl); }
  const robots = [metaOf(doc, "robots"), metaOf(doc, "googlebot")].filter(Boolean).join(" ").toLowerCase();
  info.meta_robots = robots;
  const rparts = robots.split(/[\s,]+/);
  info.noindex = robots.includes("noindex") || rparts.includes("none");
  info.page_nofollow = robots.includes("nofollow") || rparts.includes("none");

  const crumb = doc.querySelector('[itemtype*="BreadcrumbList"], .breadcrumb, .breadcrumbs, #breadcrumb, .bread-crumb, .crumb, nav[aria-label*="readcrumb"]');
  const section = metaOf(doc, "article:section");
  if (crumb) {
    const homeish = x => ["trang chu", "home", ""].includes(looseKey(x));
    const parts = [...crumb.querySelectorAll("a")].map(x => textOf(x)).filter(p => p && !homeish(p));
    info.category = parts.slice(0, 4).join(" › ");
    const links = [...crumb.querySelectorAll("a[href]")].filter(x => !homeish(x.textContent));
    if (links.length) info.category_url = joinUrl(pageUrl, links[links.length - 1].getAttribute("href"));
  }
  if (!info.category && section) info.category = section;

  doc.querySelectorAll("script, style, noscript, template, svg").forEach(x => x.remove());
  const root = findContentRoot(doc);
  info.content_found = !!root;
  const bodySrc = root || doc.body;
  info.body_text = bodySrc ? textOf(bodySrc).slice(0, 20000) : "";
  info.word_count = info.body_text ? info.body_text.split(" ").length : 0;
  const headKey = looseKey(info.title + " " + info.h1);
  if (SOFT404.some(s => headKey.includes(s)) && info.word_count < 250) info.soft_404 = true;
  const topKey = " " + looseKey(`${info.title} ${info.category} ${info.body_text.slice(0, 400)}`) + " ";
  for (const mk of SPONSOR_MARK) if (topKey.includes(" " + mk + " ")) { info.sponsored_marker = mk; break; }

  const pageDom = registrableDomain(pageUrl);
  if (root) {
    let n = 0;
    for (const a of root.querySelectorAll("a[href]")) {
      const href = joinUrl(pageUrl, a.getAttribute("href").trim());
      if (!isHttp(href)) continue;
      const d = registrableDomain(href);
      if (!d || d === pageDom || SOCIAL.has(d) || cfg.targetDomains.includes(d)) continue;
      const rel = relOf(a);
      if (rel.includes("nofollow") || rel.includes("sponsored") || rel.includes("ugc")) continue;
      n++;
    }
    info.outbound_in_content = n;
  }
  const rootSet = root ? new Set(root.querySelectorAll("a")) : new Set();
  for (const a of doc.querySelectorAll("a[href]")) {
    const raw = a.getAttribute("href").trim();
    if (!raw || /^(#|javascript:|mailto:|tel:)/i.test(raw)) continue;
    const href = joinUrl(pageUrl, raw);
    if (!href) continue;
    let target = "", via = false;
    if (cfg.isTarget(href)) target = href;
    else { const u = unwrapRedirect(href, cfg); if (u) { target = u; via = true; } }
    if (!target) continue;
    let anchor = textOf(a), isImg = false;
    if (!anchor) { const img = a.querySelector("img"); if (img) { anchor = cleanSpace(img.getAttribute("alt") || img.getAttribute("title") || ""); isImg = true; } }
    const rel = relOf(a);
    const nofollow = ["nofollow", "sponsored", "ugc"].some(x => rel.includes(x)) || info.page_nofollow;
    const [hid, why] = hiddenOf(a);
    const [before, after] = contextOf(a);
    const placement = root && rootSet.has(a) ? classifyInside(a, root, before, after) : classifyOutside(a);
    let blockOut = 0;
    const cont = a.parentElement && a.parentElement.closest("ul,ol,div,section,aside,footer,table");
    if (cont) for (const sib of cont.querySelectorAll("a[href]")) {
      const d = registrableDomain(joinUrl(pageUrl, sib.getAttribute("href")));
      if (d && d !== pageDom && !SOCIAL.has(d)) blockOut++;
    }
    info.target_links.push({href, target_url: target, anchor, is_image: isImg, rel, nofollow, new_tab: (a.getAttribute("target") || "").toLowerCase() === "_blank",
      via_redirect: via, hidden: hid, hidden_reason: why, placement, context_before: before, context_after: after, block_links_out: blockOut});
  }
  const seen = new Set(), pageKey = urlKey(pageUrl), cands = [];
  for (const a of doc.querySelectorAll("a[href]")) {
    const href = joinUrl(pageUrl, a.getAttribute("href").trim());
    if (!isHttp(href) || registrableDomain(href) !== pageDom) continue;
    const k = urlKey(href), path = (parseUrl(href) || {}).pathname || "";
    if (seen.has(k) || k === pageKey || path.length < 25) continue;
    if (!/\d{3,}|\.html?$/.test(path)) continue;
    seen.add(k);
    cands.push(href.split("#")[0]);
  }
  info.internal_samples = cands.slice(0, 12);
  return info;
}
const linkTargetKey = l => urlKey(l.target_url || l.href);

/* ============================================================== chu de === */
const REL_GOOD = "Khớp chủ đề", REL_PART = "Liên quan một phần", REL_NONE = "Không liên quan", REL_TOXIC = "Chủ đề độc hại", REL_UNKNOWN = "Không đủ nội dung để đánh giá";
function countIn(hay, needle) {
  if (!needle) return 0;
  const h = " " + hay + " ", n = " " + needle + " ";
  let c = 0, i = h.indexOf(n);
  while (i >= 0) { c++; i = h.indexOf(n, i + n.length); }
  return c;
}
function scoreTopic(page, cfg) {
  const head = looseKey(page.title + " " + page.h1), desc = looseKey(page.description), cat = looseKey(page.category), body = looseKey(page.body_text);
  if (!head && body.length < 200) return {score: 0, label: REL_UNKNOWN, hits: [], explain: "Trang không có tiêu đề/nội dung đọc được"};
  const toxic = cfg.topicToxic.filter(k => countIn(head, k) || countIn(body, k) >= 3);
  if (toxic.length) {
    const shown = toxic.map(cfg.topicDisplay);
    return {score: 0, label: REL_TOXIC, hits: [], explain: "Bài chứa nội dung nhạy cảm: " + shown.slice(0, 5).join(", ")};
  }
  let score = 0;
  const coreHead = cfg.topicCore.filter(k => countIn(head, k)), relHead = cfg.topicRelated.filter(k => countIn(head, k));
  if (coreHead.length) score += 45; else if (relHead.length) score += 40;
  const coreDesc = cfg.topicCore.filter(k => countIn(desc, k)), relDesc = cfg.topicRelated.filter(k => countIn(desc, k));
  if (coreDesc.length) score += 8; else if (relDesc.length) score += 5;
  const coreBody = cfg.topicCore.reduce((a, k) => a + countIn(body, k), 0), relBody = cfg.topicRelated.reduce((a, k) => a + countIn(body, k), 0);
  score += Math.min(35, coreBody * 7) + Math.min(25, relBody * 5);
  const all = [...cfg.topicCore, ...cfg.topicRelated];
  const catHit = all.filter(k => countIn(cat, k));
  if (catHit.length) score += 10;
  const hits = [];
  for (const k of all) if ((countIn(head, k) || countIn(body, k) || countIn(desc, k)) && !hits.includes(k)) hits.push(k);
  const s = Math.max(0, Math.min(100, Math.round(score)));
  const label = s >= cfg.goodRelevant ? REL_GOOD : s >= cfg.minRelevant ? REL_PART : REL_NONE;
  const where = [];
  if (coreHead.length || relHead.length) where.push("tiêu đề nhắc: " + (coreHead.length ? coreHead : relHead).slice(0, 3).map(cfg.topicDisplay).join(", "));
  if (coreBody || relBody) where.push(`thân bài có ${coreBody} lần từ khóa lõi, ${relBody} lần từ khóa ngành`);
  if (catHit.length) where.push("chuyên mục cùng ngành");
  return {score: s, label, hits: hits.map(cfg.topicDisplay), explain: where.length ? where.join("; ") : "Không thấy từ khóa chủ đề trong tiêu đề hay thân bài"};
}

/* ====================================================== robots / index === */
const IDX_YES = "Đã index", IDX_NO = "Chưa index", IDX_BLOCKED = "Bị chặn index", IDX_UNKNOWN = "Chưa kiểm tra";
function parseRobots(text) {
  const groups = [];
  let cur = null, lastWasAgent = false;
  for (let line of text.split(/\r?\n/)) {
    line = line.replace(/#.*$/, "").trim();
    const m = /^([A-Za-z-]+)\s*:\s*(.*)$/.exec(line);
    if (!m) continue;
    const k = m[1].toLowerCase(), v = m[2].trim();
    if (k === "user-agent") {
      if (!lastWasAgent || !cur) { cur = {agents: [], rules: []}; groups.push(cur); }
      cur.agents.push(v.toLowerCase()); lastWasAgent = true;
    } else if ((k === "allow" || k === "disallow") && cur) {
      lastWasAgent = false;
      if (v || k === "allow") cur.rules.push({allow: k === "allow", path: v});
    } else lastWasAgent = false;
  }
  return groups;
}
function robotsAllows(groups, url) {
  const p = parseUrl(url); if (!p) return true;
  const path = p.pathname + p.search;
  let g = groups.filter(x => x.agents.some(a => a !== "*" && "googlebot".includes(a.split("/")[0])));
  if (!g.length) g = groups.filter(x => x.agents.includes("*"));
  if (!g.length) return true;
  let best = null;
  for (const r of g.flatMap(x => x.rules)) {
    if (!r.path) continue;
    const re = new RegExp("^" + r.path.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\\\$$/, "$"));
    let path2 = path; try { path2 = decodeURI(path); } catch {}
    if (re.test(path) || re.test(path2)) {
      if (!best || r.path.length > best.path.length || (r.path.length === best.path.length && r.allow)) best = r;
    }
  }
  return !best || best.allow;
}

/* =============================================================== phan tich === */
const SEV_GONE = "LOẠI", SEV_MANUAL = "KIỂM TRA LẠI", SEV_REMOVE = "GỠ", SEV_WARN = "LƯU Ý", SEV_INFO = "THÔNG TIN";
const TOPIC_OK = "Khớp chủ đề", TOPIC_BAD = "Không liên quan";
const AN_EXACT = "Khớp chính xác", AN_PARTIAL = "Khớp một phần", AN_WRONG = "Sai anchor", AN_OFFPLAN = "Ngoài kế hoạch", AN_NA = "—";
const SC_SINGLE = "Chỉ trang này", SC_INBODY = "Chỉ trang này (link trong thân bài)", SC_MULTI = "Nhân bản nhiều trang", SC_SITEWIDE = "Sitewide (toàn site)", SC_SKIP = "Không kiểm tra";

function newCheck(row) {
  return {row, domain: "", tier: 3, fr: null, page: null, topic: {score: 0, label: REL_UNKNOWN, explain: ""}, index: {status: IDX_UNKNOWN, detail: ""},
    scope: {label: SC_SKIP, detail: ""}, link: null, other_links: [], plan: null, anchor_sim: 0, anchor_status: AN_NA, target_ok: null, target_note: "",
    dest_status: 0, dest_final: "", dest_note: "", dest_text: "", dest_redirected: false, anchor_ok: null, url_ok: null, ctx_ok: null,
    topic_verdict: "", duplicate_of: "", issues: [], quality: 0, action: "", action_detail: "", action_reason: ""};
}
const addIssue = (c, code, severity, text) => { if (!c.issues.some(i => i.code === code)) c.issues.push({code, severity, text}); };
const hasIssue = (c, ...codes) => c.issues.some(i => codes.includes(i.code));
const sevs = c => new Set(c.issues.map(i => i.severity));
const isGone = c => sevs(c).has(SEV_GONE);
const isManual = c => sevs(c).has(SEV_MANUAL) && !isGone(c);
const mustRemove = c => sevs(c).has(SEV_REMOVE) && !isGone(c) && !isManual(c);
const delivered = c => !!c.link && !mustRemove(c) && !isGone(c) && !isManual(c) && !c.duplicate_of;
function planOkText(c) {
  if (!c.link) return "";
  if (!c.plan) return "Không có trong kế hoạch";
  const bad = [];
  if (c.anchor_ok === false) bad.push("Anchor không khớp");
  if (c.url_ok === false) bad.push("URL đích sai");
  if (c.ctx_ok === false) bad.push("Ngữ cảnh sai kịch bản");
  return bad.length ? bad.join(" / ") : "Đúng";
}

function checkHttp(c) {
  const fr = c.fr;
  if (!fr || fr.status === 0) {
    const err = fr ? fr.error : "không rõ lỗi";
    addIssue(c, "HTTP_UNREACHABLE", SEV_MANUAL, `Công cụ không kết nối được tới bài báo (${err}) – mở trình duyệt để xác nhận`);
    return;
  }
  if (fr.challenge) { addIssue(c, "HTTP_BLOCKED", SEV_MANUAL, `Báo chặn công cụ tự động (mã ${fr.status}, trang xác minh chống bot) – mở trình duyệt để xác nhận`); return; }
  if (fr.status >= 400 && fr.status < 500) { addIssue(c, "HTTP_4XX", SEV_GONE, `Bài báo trả mã ${fr.status}`); return; }
  if (fr.status >= 500) { addIssue(c, "HTTP_5XX", SEV_MANUAL, `Máy chủ báo trả mã ${fr.status} – mở trình duyệt để xác nhận`); return; }
  if (fr.status !== 200) { addIssue(c, "HTTP_OTHER", SEV_MANUAL, `Bài báo trả mã ${fr.status} – mở trình duyệt để xác nhận`); return; }
  if (c.page && c.page.soft_404) { addIssue(c, "SOFT_404", SEV_GONE, "Trang trả mã 200 nhưng nội dung là trang báo lỗi/không tìm thấy"); return; }
  if (!c.page) { addIssue(c, "NOT_HTML", SEV_MANUAL, "Link không phải trang HTML – mở trình duyệt để xác nhận"); return; }
  if (frRedirectedElsewhere(fr)) addIssue(c, "REDIRECT", SEV_INFO, `Bài đã đổi địa chỉ, cập nhật link mới: ${fr.final_url}`);
}

function cmpTuple(a, b) { for (let i = 0; i < a.length; i++) { if (a[i] !== b[i]) return a[i] > b[i] ? 1 : -1; } return 0; }
const round3 = x => Math.round(x * 1000) / 1000;

function makeAnalyzer(cfg, plan) {
  const byTarget = new Map();
  plan.forEach(p => { const k = urlKey(p.target_url); if (!byTarget.has(k)) byTarget.set(k, []); byTarget.get(k).push(p); });
  const R = cfg.rules;
  const bestByKeyword = (text, rows) => {
    let best = null, bestS = 0;
    for (const p of rows) { const s = similarity(p.keyword, text); if (s > bestS) { best = p; bestS = s; } }
    return [best, bestS];
  };
  function pickLink(c, used) {
    const links = c.page.target_links;
    if (!links.length) return;
    const hint = c.row.anchor_hint, hintTarget = c.row.target_url_hint ? urlKey(c.row.target_url_hint) : "";
    const rank = i => {
      const l = links[i];
      return [l.hidden ? 0 : 1, hint ? round3(similarity(l.anchor, hint)) : 0, hintTarget && linkTargetKey(l) === hintTarget ? 1 : 0, byTarget.has(linkTargetKey(l)) ? 1 : 0, -i];
    };
    const free = links.map((_, i) => i).filter(i => !used.has(i));
    const pool = free.length ? free : links.map((_, i) => i);
    let best = pool[0], bestR = rank(best);
    for (const i of pool.slice(1)) { const r = rank(i); if (cmpTuple(r, bestR) > 0) { best = i; bestR = r; } }
    used.add(best);
    c.link = links[best];
    c.link_idx = best;
    c.other_links = links.filter((_, i) => i !== best);
  }
  function matchPlan(c) {
    const hint = c.row.anchor_hint;
    if (!c.link) {
      if (hint) { const [p, s] = bestByKeyword(hint, plan); if (p && s >= R.anchorPartial) c.plan = p; }
      if (!c.plan && c.row.target_url_hint) { const cands = byTarget.get(urlKey(c.row.target_url_hint)) || []; if (cands.length) c.plan = cands[0]; }
      return;
    }
    const link = c.link, same = byTarget.get(linkTargetKey(link)) || [];
    if (same.length) {
      const [p, s] = bestByKeyword(link.anchor, same);
      c.plan = p; c.anchor_sim = s; c.target_ok = true;
      if (s >= R.anchorExact) c.anchor_status = AN_EXACT;
      else if (s >= R.anchorPartial) c.anchor_status = AN_PARTIAL;
      else {
        c.anchor_status = AN_WRONG;
        const [hp, hs] = hint ? bestByKeyword(hint, same) : [null, 0];
        if (hp && hs >= R.anchorPartial) { c.plan = hp; c.anchor_sim = similarity(hp.keyword, link.anchor); return; }
        const [op, os] = bestByKeyword(link.anchor, plan);
        if (op && os >= R.anchorPartial) {
          c.plan = op; c.anchor_sim = os; c.target_ok = false;
          c.anchor_status = os >= R.anchorExact ? AN_EXACT : AN_PARTIAL;
          c.target_note = `Kế hoạch: ${op.target_url} | Thực tế: ${link.target_url}`;
        }
      }
      return;
    }
    const [p, s] = bestByKeyword(link.anchor, plan);
    if (p && s >= R.anchorPartial) {
      c.plan = p; c.anchor_sim = s; c.target_ok = false;
      c.anchor_status = s >= R.anchorExact ? AN_EXACT : AN_PARTIAL;
      c.target_note = `Kế hoạch: ${p.target_url} | Thực tế: ${link.target_url}`;
    } else { c.anchor_status = AN_OFFPLAN; c.target_ok = false; c.target_note = "URL đích và anchor đều không có trong kế hoạch"; }
  }
  const scenario = p => cleanSpace(`${p.desc_before} ${p.keyword} ${p.desc_after}`);
  function contextOk(link, p) {
    if (!p.desc_before && !p.desc_after) return null;
    let ok = true;
    if (p.desc_before) { const b = normKey(link.context_before), w = normKey(p.desc_before); ok = ok && (b === w || b.endsWith(" " + w)); }
    if (p.desc_after) { const a = normKey(link.context_after), w = normKey(p.desc_after); ok = ok && (a === w || a.startsWith(w + " ")); }
    return ok;
  }
  function judge(c) {
    const page = c.page, link = c.link, p = c.plan;
    if (c.duplicate_of) addIssue(c, "DUPLICATE", SEV_INFO, `Dòng trùng lặp với STT ${c.duplicate_of} (cùng link báo, cùng anchor) – chỉ tính 1 lần`);
    if (isGone(c) || isManual(c)) return;
    if (!link) {
      if (page && page.target_mentioned_in_source)
        addIssue(c, "NO_LINK", SEV_GONE, `Không có link về ${cfg.targetDomain} (mã nguồn có nhắc tên miền – có thể link chèn bằng JavaScript, nên mở tay xem lại)`);
      else addIssue(c, "NO_LINK", SEV_GONE, `Không có link về ${cfg.targetDomain} trên trang`);
      return;
    }
    if (c.topic.label === REL_UNKNOWN) { c.topic_verdict = "Không đủ nội dung"; addIssue(c, "TOPIC_UNKNOWN", SEV_WARN, "Không đọc được nội dung bài để đánh giá chủ đề"); }
    else if (c.topic.label === REL_TOXIC) { c.topic_verdict = TOPIC_BAD; addIssue(c, "TOPIC_TOXIC", SEV_REMOVE, `Bài thuộc chủ đề cấm – ${c.topic.explain}`); }
    else if (c.topic.score >= cfg.minRelevant) c.topic_verdict = TOPIC_OK;
    else { c.topic_verdict = TOPIC_BAD; addIssue(c, "TOPIC_OFF", SEV_REMOVE, `Bài không liên quan chủ đề – ${c.topic.explain}`); }
    if (link.hidden) addIssue(c, "HIDDEN", SEV_REMOVE, `Link bị ẩn với người đọc (${link.hidden_reason})`);
    if (c.index.status === IDX_BLOCKED) addIssue(c, "NOINDEX", SEV_REMOVE, `Trang bị chặn index – ${c.index.detail}`);
    if (!p) addIssue(c, "OFF_PLAN", SEV_REMOVE, `Anchor "${link.anchor}" → ${link.target_url} không có trong kế hoạch`);
    else {
      c.anchor_ok = normKey(link.anchor) === normKey(p.keyword);
      c.url_ok = linkTargetKey(link) === urlKey(p.target_url);
      c.ctx_ok = contextOk(link, p);
      if (!c.anchor_ok) addIssue(c, "WRONG_ANCHOR", SEV_REMOVE, `Anchor không khớp: kế hoạch "${p.keyword}", thực tế "${link.anchor}"`);
      if (c.ctx_ok === false) addIssue(c, "CONTEXT_OFF", SEV_REMOVE, `Ngữ cảnh sai kịch bản: kế hoạch "${scenario(p)}", thực tế "${cleanSpace(link.context_before + " " + link.anchor + " " + link.context_after)}"`);
      if (!c.url_ok) addIssue(c, "WRONG_TARGET", SEV_REMOVE, `URL đích sai: đang trỏ ${link.target_url}, kế hoạch ${p.target_url}`);
    }
    if (link.via_redirect) addIssue(c, "VIA_REDIRECT", SEV_REMOVE, `Link đi qua trang trung gian (${link.href.slice(0, 90)}), không trỏ thẳng về URL đích`);
    if (c.dest_text && (c.dest_status !== 200 || c.dest_redirected)) addIssue(c, "DEST_BROKEN", SEV_REMOVE, `Link đích hoạt động bất thường: ${c.dest_note}`);
    if (p && p.dofollow && link.nofollow) addIssue(c, "NOFOLLOW", SEV_REMOVE, `Kế hoạch dofollow nhưng link là nofollow (rel="${link.rel}")`);
    if (link.placement === PL_FOOTER) addIssue(c, "PLACE_FOOTER", SEV_WARN, "Link đặt ở footer");
    if ([SC_MULTI, SC_SITEWIDE].includes(c.scope.label)) addIssue(c, "REPLICATED", SEV_WARN, `${c.scope.label}: ${c.scope.detail}`);
    if (page && page.outbound_in_content > R.maxOutbound) addIssue(c, "MANY_OUTBOUND", SEV_WARN, `Thân bài có ${page.outbound_in_content} link dofollow ra site khác (dấu hiệu bài bán link)`);
    if (c.other_links.length) addIssue(c, "OTHER_LINKS", SEV_INFO, `Trang còn ${c.other_links.length} link khác về site: ` + c.other_links.slice(0, 3).map(l => `"${l.anchor}" → ${l.target_url}`).join("; "));
  }
  return {pickLink, matchPlan, judge};
}

/* ===================================================== doi chieu ke hoach === */
const ACT_KEEP = "GIỮ", ACT_REMOVE = "XÓA LINK", ACT_MANUAL = "KIỂM TRA LẠI", ACT_DUP = "BỎ DÒNG TRÙNG";
const PLACE_PTS = {[PL_IN_TEXT]: 20, [PL_IN_LINE]: 15, [PL_IN_BOX]: 12, [PL_BOX]: 10, [PL_SIDEBAR]: 9, [PL_ADS]: 8, [PL_OTHER]: 7, [PL_HEADER]: 6, [PL_FOOTER]: 4};
function scoreQuality(c) {
  if (!c.link || !c.fr || c.fr.status !== 200) return 0;
  let s = ({1: 30, 2: 22})[c.tier] || 10;
  s += c.topic.score * 0.3;
  s += PLACE_PTS[c.link.placement] ?? 7;
  s += c.index.status === IDX_YES ? 10 : c.index.status === IDX_UNKNOWN ? 6 : 0;
  s += c.link.nofollow ? 0 : 5;
  s += c.anchor_status === AN_EXACT ? 5 : c.anchor_status === AN_PARTIAL ? 3 : 0;
  if (hasIssue(c, "MANY_OUTBOUND")) s -= 8;
  if (hasIssue(c, "REPLICATED")) s -= c.scope.label === SC_SITEWIDE ? 8 : 6;
  if (mustRemove(c)) s = Math.min(s, 30);
  if (hasIssue(c, "HIDDEN", "TOPIC_TOXIC")) s = Math.min(s, 5);
  return Math.max(0, Math.min(100, Math.round(s)));
}
const reasons = (c, ...sv) => c.issues.filter(i => sv.includes(i.severity)).map(i => i.text).join("; ");

const checkKey = c => urlKey(c.row.article_url) + "|" + looseKey(c.row.anchor_hint);
/* overrides: {checkKey: {action: "GIỮ"|"XÓA LINK", note}} do nguoi dung chinh tay. Link chinh tay giu nguyen quyet dinh,
 * so link dat / can bu / can xoa vi du duoc tinh lai theo quyet dinh do. */
function reconcile(checks, plan, cfg, overrides) {
  const tol = cfg.rules.overTolerance;
  const ov = overrides && Object.keys(overrides).length ? overrides : null;
  if (ov) {
    reconcile(checks, plan, cfg, null);
    for (const c of checks) { c.auto_action = c.action; c.auto_reason = c.action_reason || ""; }
  }
  for (const c of checks) {
    c.quality = scoreQuality(c); c.action = c.action_detail = c.action_reason = "";
    const o = ov && !c.duplicate_of ? ov[checkKey(c)] : null, a = o && (typeof o === "string" ? o : o.action);
    c.forced = a === ACT_KEEP || a === ACT_REMOVE ? a : null;
    c.forced_note = c.forced && o && typeof o === "object" ? cleanSpace(o.note || "") : "";
  }
  const fKeep = c => c.forced === ACT_KEEP, fRemove = c => c.forced === ACT_REMOVE;
  const byPlan = new Map();
  for (const c of checks) if (c.plan) { if (!byPlan.has(c.plan)) byPlan.set(c.plan, []); byPlan.get(c.plan).push(c); }
  const stats = [];
  for (const p of plan) {
    const st = {plan: p, checks: byPlan.get(p) || []};
    const group = st.checks.filter(c => !c.duplicate_of);
    st.reported = st.checks.length;
    st.actual = group.filter(c => c.link).length;
    const valid = group.filter(c => fKeep(c) || (!fRemove(c) && delivered(c)));
    const removes = group.filter(c => !fKeep(c) && !isGone(c) && (fRemove(c) || mustRemove(c)));
    st.valid = valid.length;
    st.dropped = group.filter(c => isGone(c) && !fKeep(c)).length;
    st.unverified = group.filter(c => isManual(c) && !c.forced).length;
    st.surplus = Math.max(0, st.valid - p.qty);
    const trimmable = valid.filter(c => !fKeep(c));
    st.trim = st.surplus > tol ? Math.min(st.surplus, trimmable.length) : 0;
    for (const c of removes) { c.action = ACT_REMOVE; c.action_detail = "Gỡ link khỏi bài"; c.action_reason = reasons(c, SEV_REMOVE); }
    const trimSet = new Set(trimmable.map((c, i) => [c, i]).sort((a, b) => a[0].quality - b[0].quality || a[1] - b[1]).slice(0, st.trim).map(x => x[0]));
    for (const c of valid) {
      if (trimSet.has(c)) {
        c.action = ACT_REMOVE; c.action_detail = "Gỡ link khỏi bài (dư so với kế hoạch)";
        c.action_reason = `Dư link: anchor "${p.keyword}" kế hoạch ${p.qty} link, đang có ${st.valid} link đạt (dư ${st.surplus}, vượt ngưỡng +${tol}); giữ lại các link chất lượng cao hơn`;
      } else { c.action = ACT_KEEP; c.action_detail = ""; }
    }
    st.kept = st.valid - st.trim;
    st.to_remove = removes.length + st.trim + st.dropped;
    st.shortage = Math.max(0, p.qty - st.kept - st.unverified);
    st.topup_target = p.target_url; st.topup_note = "";
    for (const c of st.checks) {
      if (!c.link || !c.dest_text || urlKey(c.link.target_url) !== urlKey(p.target_url)) continue;
      if (c.dest_status === 200 && c.dest_redirected && c.dest_final) { st.topup_target = c.dest_final; st.topup_note = `URL kế hoạch ${p.target_url} đang chuyển hướng (${c.dest_text}) sang URL này`; }
      else if (c.dest_status !== 200) st.topup_note = `URL đích kế hoạch đang lỗi (${c.dest_text}) – cần chọn URL khác trước khi gửi`;
      break;
    }
    const parts = [st.shortage ? `Thiếu ${st.shortage} – cần bù ${st.shortage}` : st.trim ? `Dư ${st.surplus} – xóa ${st.trim}` : st.surplus ? `Dư ${st.surplus} – chấp nhận` : "Đủ"];
    if (st.unverified) parts.push(`${st.unverified} bài chờ kiểm tra lại`);
    st.status = parts.join("; ");
    stats.push(st);
  }
  for (const c of checks) {
    if (c.duplicate_of) { c.action = ACT_DUP; c.action_detail = `Trùng với STT ${c.duplicate_of}, chỉ tính 1 lần`; }
    else if (c.forced) {
      c.action = c.forced;
      c.action_detail = c.forced === ACT_REMOVE && !isGone(c) ? "Gỡ link khỏi bài" : "";
      const auto = c.auto_action === c.forced ? "" : ` – công cụ đề xuất ${c.auto_action}${c.auto_reason ? ": " + c.auto_reason : ""}`;
      c.action_reason = "Chỉnh tay" + (c.forced_note ? ": " + c.forced_note : "") + auto;
      c.partner_reason = c.forced === ACT_REMOVE ? (c.forced_note || c.auto_reason || "Bên đặt link yêu cầu gỡ sau khi rà soát") : "";
    }
    else if (isGone(c)) { c.action = ACT_REMOVE; c.action_detail = ""; c.action_reason = reasons(c, SEV_GONE); }
    else if (isManual(c)) { c.action = ACT_MANUAL; c.action_detail = "Tick chọn bài này rồi bấm “Kiểm tra lại” (hoặc mở trình duyệt kiểm tra): " + reasons(c, SEV_MANUAL); }
    else if (!c.plan && c.link) { c.action = ACT_REMOVE; c.action_detail = "Gỡ link khỏi bài"; c.action_reason = reasons(c, SEV_REMOVE) || "Link không thuộc kế hoạch"; }
  }
  const sum = (arr, f) => arr.reduce((a, x) => a + f(x), 0);
  const sm = {
    planTotal: sum(plan, p => p.qty), planRows: plan.length, reported: checks.length, uniqueArticles: new Set(checks.map(c => c.row.article_url)).size,
    valid: sum(stats, s => s.valid), fulfilled: sum(stats, s => Math.min(s.kept, s.plan.qty)),
    keep: checks.filter(c => c.action === ACT_KEEP).length, remove: checks.filter(c => c.action === ACT_REMOVE).length, trim: sum(stats, s => s.trim),
    drop: checks.filter(c => isGone(c) && !c.duplicate_of && !fKeep(c)).length, overridden: checks.filter(c => c.forced).length, manual: checks.filter(c => c.action === ACT_MANUAL).length,
    offPlan: checks.filter(c => !c.plan && c.link && !c.duplicate_of).length, duplicates: checks.filter(c => c.duplicate_of).length,
    shortage: sum(stats, s => s.shortage), topupRows: stats.filter(s => s.shortage).length, surplus: sum(stats, s => s.surplus), tolerance: tol,
  };
  return {stats, sm};
}

/* ================================================================= bao cao === */
function httpText(fr) {
  if (!fr) return "Lỗi kết nối";
  if (fr.status === 0) return /^Redirect lòng vòng/.test(fr.error || "") ? "Redirect lòng vòng" : "Lỗi kết nối";
  if (frRedirectedElsewhere(fr) && fr.chain && fr.chain.length) return `${fr.chain[0][0]} → ${fr.status}`;
  return String(fr.status);
}
function placementText(c) {
  if (!c.link) return "";
  const pl = c.link.placement;
  if ([PL_IN_TEXT, PL_IN_LINE, PL_IN_BOX].includes(pl)) return "Trong nội dung bài";
  if (pl === PL_HEADER) return PL_OTHER;
  return pl;
}
function relText(c) {
  const lk = c.link; if (!lk) return "";
  const rel = cleanSpace(lk.rel);
  if (lk.nofollow) return rel && rel.toLowerCase() !== "nofollow" ? `nofollow (rel="${rel}")` : rel ? "nofollow" : "nofollow (meta robots của trang)";
  return rel ? `dofollow (rel="${rel}")` : "dofollow";
}
function linkFields(c) {
  const fr = c.fr, lk = c.link, stop = isGone(c) || c.action === ACT_MANUAL || c.action === ACT_DUP;
  const newUrl = fr && frRedirectedElsewhere(fr) && fr.status === 200 ? fr.final_url : "";
  let hasLink = "";
  if (fr && fr.status === 200 && !hasIssue(c, "SOFT_404")) hasLink = lk ? "Có" : "Không";
  const shown = c.issues.filter(i => i.code !== "REDIRECT" && i.code !== "DUPLICATE");
  return {
    stt: c.row.stt, url: c.row.article_url, http: httpText(fr), newUrl, action: c.action, todo: isGone(c) ? "" : c.action_detail, hasLink,
    placement: stop ? "" : placementText(c),
    anchorFull: stop || !lk ? "" : cleanSpace(`${lk.context_before} ${lk.anchor} ${lk.context_after}`),
    anchor: stop || !lk ? "" : lk.anchor, target: stop || !lk ? "" : lk.target_url,
    planOk: stop ? "" : planOkText(c), planStt: c.plan && !stop ? c.plan.stt : "", dest: stop ? "" : c.dest_text, rel: stop ? "" : relText(c),
    topic: stop ? "" : c.topic_verdict, issues: stop ? "" : shown.map(i => "- " + i.text).join("\n"), domain: c.domain,
    reason: c.action_reason, quality: c.quality,
    key: c.duplicate_of ? "" : checkKey(c), manual: c.forced ? 1 : 0, auto: c.forced ? c.auto_action : c.action, manualNote: c.forced_note || "",
  };
}
const planFields = st => ({stt: st.plan.stt, before: st.plan.desc_before, keyword: st.plan.keyword, after: st.plan.desc_after, target: st.plan.target_url,
  qty: st.plan.qty, actual: st.actual, valid: st.valid, remove: st.to_remove, shortage: st.shortage, surplus: st.surplus, status: st.status});
function removalFields(checks) {
  const out = [];
  for (const c of checks) {
    if (c.action !== ACT_REMOVE) continue;
    if (isGone(c) || !c.link) {
      out.push({kind: ACT_REMOVE, article: c.row.article_url, anchor: c.row.anchor_hint, target: c.row.target_url_hint || (c.plan ? c.plan.target_url : ""), reason: c.forced ? c.partner_reason : c.action_reason, stt: c.row.stt});
      continue;
    }
    let reason = c.forced ? c.partner_reason : c.action_reason;
    if (c.fr && frRedirectedElsewhere(c.fr) && c.fr.status === 200) reason += ` (bài đã chuyển sang ${c.fr.final_url})`;
    out.push({kind: ACT_REMOVE, article: c.row.article_url, anchor: c.link.anchor, target: c.link.target_url, reason, stt: c.row.stt});
  }
  return out.map((r, i) => ({n: i + 1, ...r}));
}
function topupFields(stats) {
  const out = [];
  for (const st of stats) {
    if (!st.shortage) continue;
    const p = st.plan;
    let note = `Kế hoạch ${p.qty} link, đang đạt ${st.kept}`;
    if (st.unverified) note += `, ${st.unverified} bài chờ kiểm tra lại`;
    if (st.topup_note) note += ". " + st.topup_note;
    out.push({before: p.desc_before, keyword: p.keyword, after: p.desc_after, dofollow: p.dofollow ? 1 : 0, target: st.topup_target, qty: st.shortage, note, planStt: p.stt});
  }
  return out.map((r, i) => ({n: i + 1, ...r}));
}
function conclusions(sm) {
  const out = [`Đạt ${sm.fulfilled}/${sm.planTotal} link theo kế hoạch` + (sm.shortage ? `, thiếu ${sm.shortage} link ở ${sm.topupRows} anchor (cần bù bằng gói mới)` : "")
    + (sm.surplus ? `, dư ${sm.surplus} link` : "") + "."];
  out.push(`Giữ ${sm.keep} link đạt yêu cầu.`);
  if (sm.remove) {
    const notOk = sm.remove - sm.drop - sm.trim, d = [];
    if (notOk) d.push(`${notOk} link chưa đạt`);
    if (sm.drop) d.push(`${sm.drop} bài lỗi 4xx hoặc không có link về site`);
    if (sm.trim) d.push(`${sm.trim} link dư vượt ngưỡng +${sm.tolerance}/anchor`);
    out.push(`Xóa ${sm.remove} link (${d.join(", ")}).`);
  }
  if (sm.shortage) out.push(`Cần bù ${sm.shortage} link mới cho ${sm.topupRows} anchor (cùng định dạng file kế hoạch).`);
  if (sm.overridden) out.push(`${sm.overridden} link đã được chỉnh tay Giữ/Xóa (con số trên đã tính theo quyết định chỉnh tay).`);
  if (sm.manual) out.push(`${sm.manual} bài chưa kiểm tra được (lỗi 5xx hoặc không kết nối): nên kiểm tra lại trước khi gửi đối tác.`);
  return out;
}

/* ============================================================ chay mot luot === */
const CHALLENGE = /cf-chl|challenge-platform|just a moment\.\.\.|attention required! \| cloudflare|ddos-guard|captcha-delivery/i;

async function pool(items, n, fn, signal) {
  let next = 0;
  const worker = async () => {
    while (next < items.length) {
      if (signal && signal.aborted) throw new DOMException("Đã dừng", "AbortError");
      const i = next++;
      await fn(items[i], i);
    }
  };
  await Promise.all(Array.from({length: Math.min(n, items.length) || 1}, worker));
}

function cleanPlan(rows) {
  const out = [];
  (rows || []).forEach((r, i) => {
    const url = cleanSpace(nfc(r.target_url));
    if (!isHttp(url)) return;
    let qty = parseInt(r.qty, 10); if (!(qty >= 1)) qty = 1;
    out.push({stt: cleanSpace(nfc(r.stt)) || String(i + 1), desc_before: cleanSpace(nfc(r.desc_before)), keyword: cleanSpace(nfc(r.keyword)),
      desc_after: cleanSpace(nfc(r.desc_after)), dofollow: r.dofollow !== false, target_url: url, qty});
  });
  return out;
}
function cleanDeployed(rows) {
  const out = [];
  (rows || []).forEach((r, i) => {
    const url = cleanSpace(nfc(r.article_url));
    if (!isHttp(url)) return;
    out.push({stt: cleanSpace(nfc(r.stt)) || String(i + 1), article_url: url, anchor_hint: cleanSpace(nfc(r.anchor_hint)), target_url_hint: cleanSpace(nfc(r.target_url_hint))});
  });
  return out;
}

/* state: {articles: {url: {fr, page}}, dests: {url: fr}, probes: {url: {targets, samples}|null}, robots: {base: groups|null}}
 * recheck: danh sach URL bai bao can tai lai (cac bai khac dung ket qua da luu). */
async function runJob(opts) {
  const cfg = makeConfig(opts.config);
  const plan = cleanPlan(opts.plan), rows = cleanDeployed(opts.deployed);
  if (!plan.length) throw new Error("Kế hoạch không có dòng hợp lệ (cần URL đích bắt đầu bằng http).");
  if (!rows.length) throw new Error("Danh sách đối tác không có link hợp lệ.");
  if (!cfg.targetDomain) {
    const c = new Map(); plan.forEach(p => { const d = registrableDomain(p.target_url); c.set(d, (c.get(d) || 0) + 1); });
    const best = [...c.entries()].sort((a, b) => b[1] - a[1])[0][0];
    return runJob({...opts, config: {...opts.config, targetDomain: best}});
  }
  const state = opts.state || {};
  state.articles = state.articles || {}; state.dests = state.dests || {}; state.probes = state.probes || {}; state.robots = state.robots || {};
  for (const u of opts.recheck || []) delete state.articles[u];
  const signal = opts.signal, progress = opts.onProgress || (() => {}), checkpoint = opts.onCheckpoint || (() => {});
  const fetcher = new Fetcher(cfg, {fetchImpl: opts.fetchImpl, redirectLog: opts.redirectLog, signal});
  const workers = Math.max(1, cfg.http.workers | 0);

  const toPage = (fr, url) => {
    if (!(fr.status === 200 && fr.content && frIsHtml(fr))) return null;
    const page = parsePage(fr.content, fr.final_url || url, cfg);
    page.topic = scoreTopic(page, cfg);
    delete page.body_text;
    return page;
  };
  /* B1: tai tung bai bao (bai da co trong state thi bo qua) */
  const unique = [...new Set(rows.map(r => r.article_url))];
  const todo = unique.filter(u => !state.articles[u]);
  let done = unique.length - todo.length, sinceSave = 0;
  progress({phase: "fetch", done, total: unique.length});
  await pool(todo, workers, async url => {
    let fr = await fetcher.get(url), page = null;
    if ([403, 429, 503].includes(fr.status) && CHALLENGE.test(fr.content.slice(0, 20000))) fr.challenge = true;
    page = toPage(fr, url);
    if (page && !page.target_links.length) {
      await sleep(cfg.http.noLinkRetryDelay * 1000);
      const fr2 = await fetcher.get(url, {useCache: false, variant: "#lan-2"});
      const page2 = toPage(fr2, url);
      if (page2 && page2.target_links.length) { fr = fr2; page = page2; }
    }
    state.articles[url] = {fr: frLite(fr), page};
    done++; sinceSave++;
    progress({phase: "fetch", done, total: unique.length, url});
    if (sinceSave >= 15) { sinceSave = 0; await checkpoint(state); }
  }, signal);
  await checkpoint(state);

  /* B2: ghep tung dong voi link tim thay */
  const A = makeAnalyzer(cfg, plan);
  const used = new Map(), seenPairs = new Map(), checks = [];
  for (const r of rows) {
    const rec = state.articles[r.article_url] || {fr: null, page: null};
    const c = newCheck(r);
    c.fr = rec.fr; c.page = rec.page;
    c.domain = registrableDomain(r.article_url); c.tier = cfg.tierOf(c.domain);
    const pair = urlKey(r.article_url) + "|" + looseKey(r.anchor_hint);
    if (seenPairs.has(pair)) c.duplicate_of = seenPairs.get(pair); else seenPairs.set(pair, r.stt);
    checkHttp(c);
    if (c.page && c.fr && c.fr.status === 200 && !isGone(c)) {
      if (!used.has(r.article_url)) used.set(r.article_url, new Set());
      A.pickLink(c, used.get(r.article_url));
      if (c.link) c.topic = c.page.topic || c.topic;
    }
    A.matchPlan(c);
    checks.push(c);
  }

  /* B3: index (robots), pham vi lap, bam thu link dich */
  const probePage = async url => {
    if (url in state.probes) return state.probes[url];
    const fr = await fetcher.get(url);
    let out = null;
    if (fr.status === 200 && fr.content && !frRedirectedElsewhere(fr)) {
      const pg = parsePage(fr.content, fr.final_url || url, cfg);
      out = {targets: pg.target_links.map(linkTargetKey), samples: pg.internal_samples};
    }
    state.probes[url] = out;
    return out;
  };
  const robotsFor = async url => {
    const p = parseUrl(url); if (!p) return null;
    const base = p.protocol + "//" + p.host;
    if (base in state.robots) return state.robots[base];
    const fr = await fetcher.get(base + "/robots.txt");
    const out = fr.status === 200 && fr.content && !/<html/i.test(fr.content.slice(0, 500)) ? parseRobots(fr.content) : null;
    state.robots[base] = out;
    return out;
  };
  const indexOf = async c => {
    const url = c.fr.final_url || c.row.article_url;
    if (c.fr.status && c.fr.status !== 200) return {status: IDX_UNKNOWN, detail: "Trang không trả mã 200 nên không xét index"};
    if (c.page.noindex) return {status: IDX_BLOCKED, detail: `Thẻ meta robots: "${c.page.meta_robots}"`};
    if (/noindex/i.test(c.fr.x_robots || "")) return {status: IDX_BLOCKED, detail: `Header X-Robots-Tag: ${c.fr.x_robots}`};
    try { const g = await robotsFor(url); if (g && !robotsAllows(g, url)) return {status: IDX_BLOCKED, detail: "robots.txt chặn Googlebot thu thập URL này"}; } catch {}
    return {status: IDX_UNKNOWN, detail: "Chưa kiểm tra index Google – bấm link site: để kiểm tra tay"};
  };
  const scopeOf = async c => {
    const link = c.link, articleUrl = c.fr.final_url || c.row.article_url;
    if (IN_ARTICLE.has(link.placement)) return {label: SC_INBODY, detail: "Link chèn trong thân bài nên chỉ thuộc bài này"};
    if (!cfg.checkScope) return {label: SC_SKIP, detail: "Đã tắt kiểm tra phạm vi lặp"};
    const p = parseUrl(articleUrl); if (!p) return {label: SC_SKIP, detail: ""};
    const home = p.protocol + "//" + p.host + "/", me = urlKey(articleUrl), tk = linkTargetKey(link);
    let hitHome = false, hitCat = false, hasCat = false, hitOther = 0, nOther = 0, probed = 0;
    let poolUrls = [...(c.page.internal_samples || [])];
    let got = await probePage(home);
    if (got) { probed++; hitHome = got.targets.includes(tk); poolUrls = poolUrls.concat(got.samples); }
    if (c.page.category_url && ![urlKey(home), me].includes(urlKey(c.page.category_url))) {
      hasCat = true;
      got = await probePage(c.page.category_url);
      if (got) { probed++; hitCat = got.targets.includes(tk); poolUrls = got.samples.concat(poolUrls); }
    }
    const seen = new Set([me, urlKey(home)]);
    for (const cand of poolUrls) {
      if (nOther >= cfg.rules.probePages) break;
      const k = urlKey(cand); if (seen.has(k)) continue; seen.add(k);
      got = await probePage(cand); if (!got) continue;
      probed++; nOther++; if (got.targets.includes(tk)) hitOther++;
    }
    if (!probed) return {label: SC_SKIP, detail: "Không tải được trang nào khác để so sánh"};
    const bits = ["trang chủ: " + (hitHome ? "có" : "không")];
    if (hasCat) bits.push("chuyên mục: " + (hitCat ? "có" : "không"));
    if (nOther) bits.push(`bài khác: ${hitOther}/${nOther}`);
    let detail = `Thử ${probed} trang cùng site – ` + bits.join(", ");
    let label;
    if (hitHome && (hitOther > 0 || hitCat)) label = SC_SITEWIDE;
    else if (hitOther > 0 || hitCat || hitHome) label = SC_MULTI;
    else { label = SC_SINGLE; if (link.placement === PL_IN_BOX) detail += " (khối nằm trong bài)"; }
    return {label, detail};
  };
  const destOf = async c => {
    const url = c.link.target_url || c.link.href;
    let fr = state.dests[url];
    if (!fr) { fr = frLite(await fetcher.get(url)); state.dests[url] = fr; }
    c.dest_status = fr.status; c.dest_final = fr.final_url;
    c.dest_redirected = fr.status === 200 && frRedirectedElsewhere(fr);
    if (fr.status === 0) { c.dest_text = "Lỗi kết nối"; c.dest_note = `không mở được link đích (${fr.error})`; }
    else if (frRedirectedElsewhere(fr) && fr.chain && fr.chain.length) { c.dest_text = `${fr.chain[0][0]} → ${fr.status}`; c.dest_note = `link đích chuyển hướng (${c.dest_text}) sang ${fr.final_url}`; }
    else { c.dest_text = String(fr.status); c.dest_note = fr.status === 200 ? "" : `link đích trả mã ${fr.status}`; }
  };
  const withLink = checks.filter(c => c.link && c.page);
  let done2 = 0;
  progress({phase: "enrich", done: 0, total: withLink.length});
  await pool(withLink, workers, async c => {
    c.index = await indexOf(c);
    c.scope = await scopeOf(c);
    if (cfg.checkDest) await destOf(c);
    done2++;
    progress({phase: "enrich", done: done2, total: withLink.length});
  }, signal);
  await checkpoint(state);

  for (const c of checks) A.judge(c);
  const {stats, sm} = reconcile(checks, plan, cfg, opts.overrides);
  return {
    targetDomain: cfg.targetDomain,
    checks: checks.map(linkFields),
    meta: {planStats: stats.map(planFields), removals: removalFields(checks), topups: topupFields(stats), targetDomain: cfg.targetDomain},
    summary: sm, conclusions: conclusions(sm),
  };
}

G.TL = {
  runJob, makeConfig, parsePage, parseHtml, scoreTopic, similarity, looseKey, normKey, cleanSpace, stripAccents, urlKey, normUrl, registrableDomain, joinUrl,
  browserFetch, decodeBody, Fetcher, DEFAULT_TOXIC, DEFAULT_TIERS, DEFAULT_HTTP, textOf, metaOf, isHttp, parseRobots, robotsAllows,
  ACT_KEEP, ACT_REMOVE, ACT_MANUAL, ACT_DUP,
};
})(typeof window !== "undefined" ? window : globalThis);
