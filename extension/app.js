"use strict";
/* Giao dien cong cu: danh sach luot kiem tra, man hinh tao luot moi, ket qua 4 tab, kiem tra lai, tai Excel.
 * Du lieu luu trong IndexedDB cua trinh duyet (chi tren may nay). Viec kiem tra do engine.js chay ngay tai trang nay. */

/* ============================================================ tien ich === */
function el(tag, attrs, ...kids){
  const n = document.createElement(tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)){
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "hidden") n.hidden = !!v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()){
    if (kid == null || kid === false) continue;
    n.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return n;
}
const $ = id => document.getElementById(id);
function safeLink(url, text, cls){
  const t = text == null ? url : text;
  if (typeof url === "string" && /^https?:\/\//i.test(url))
    return el("a", {href: url, target: "_blank", rel: "noopener noreferrer", class: cls || null}, t);
  return el("span", {class: cls || null}, t);
}
let toastTimer;
function toast(msg){ const t = $("toast"); t.textContent = msg; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => t.hidden = true, 4200); }
const stripAccents = s => TL.stripAccents(s);
const looseKey = s => TL.looseKey(s);
const clean = s => TL.cleanSpace(s);
function fmtDate(iso){ try { const d = new Date(iso); if (isNaN(d)) return ""; return d.toLocaleString("vi-VN", {day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit"}); } catch { return ""; } }
function hostOf(u){ try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } }
function pathOf(u){ try { const x = new URL(u); return decodeURI(x.pathname + x.search); } catch { return u; } }
const slugOf = s => stripAccents(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 50);
function saveFile(name, blob){
  const url = URL.createObjectURL(blob), a = el("a", {href: url, download: name});
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
const XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const VERSION = (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.getManifest) ? chrome.runtime.getManifest().version : "dev";

/* =========================================================== luu tru === */
const DB = {
  _db: null,
  open(){
    if (this._db) return Promise.resolve(this._db);
    return new Promise((res, rej) => {
      const r = indexedDB.open("textlink-bao", 1);
      r.onupgradeneeded = () => { for (const s of ["jobs", "inputs", "states", "results"]) if (!r.result.objectStoreNames.contains(s)) r.result.createObjectStore(s, {keyPath: "id"}); };
      r.onsuccess = () => { this._db = r.result; res(r.result); };
      r.onerror = () => rej(r.error);
    });
  },
  async tx(store, mode, fn){
    const db = await this.open();
    return new Promise((res, rej) => {
      const t = db.transaction(store, mode), s = t.objectStore(store), req = fn(s);
      t.oncomplete = () => res(req && req.result); t.onerror = () => rej(t.error); t.onabort = () => rej(t.error);
    });
  },
  get(store, id){ return this.tx(store, "readonly", s => s.get(id)); },
  put(store, obj){ return this.tx(store, "readwrite", s => s.put(obj)); },
  del(store, id){ return this.tx(store, "readwrite", s => s.delete(id)); },
  all(store){ return this.tx(store, "readonly", s => s.getAll()); },
};
const LS = {
  get(k, d){ try { const v = JSON.parse(localStorage.getItem(k) || "null"); return v == null ? d : v; } catch { return d; } },
  set(k, v){ try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};

/* ==================================================== doc file dau vao === */
const PLAN_ALIASES = {
  stt: ["stt", "so thu tu", "no", "index"],
  desc_before: ["mo ta truoc", "mota truoc", "text truoc", "truoc", "prefix", "noi dung truoc", "mo ta dau"],
  keyword: ["tu khoa", "tu khoa gan link", "tu khoa chinh", "anchor", "anchor text", "keyword", "key", "text gan link"],
  desc_after: ["mo ta sau", "mota sau", "text sau", "sau", "suffix", "noi dung sau", "mo ta cuoi"],
  dofollow: ["dofollow", "do follow", "follow", "thuoc tinh link", "rel"],
  target_url: ["url dich", "link dich", "trang dich", "url target", "target url", "url can gan", "landing page", "url"],
  qty: ["so link", "so luong", "so luong link", "sl", "quantity", "so bai"],
};
const DEP_ALIASES = {
  stt: ["stt", "so thu tu", "no", "index"],
  article_url: ["link", "link bao", "link bai", "link bai viet", "url bao", "duong dan", "link da dang", "link trien khai", "url bai viet", "link da di", "url"],
  anchor_hint: ["quang cao", "anchor", "anchor text", "tu khoa", "textlink", "text link", "noi dung quang cao", "key", "tu khoa gan link"],
  target_url_hint: ["url dich", "link dich", "trang dich", "target url", "url target"],
};
const FIELD_LABEL = {stt: "STT", desc_before: "Mô tả trước", keyword: "Từ khóa", desc_after: "Mô tả sau", dofollow: "Dofollow",
  target_url: "URL đích", qty: "Số link", article_url: "Link báo", anchor_hint: "Anchor đã đi", target_url_hint: "URL đích"};

function mapColumns(header, aliases){
  const keys = header.map(looseKey), used = new Set(), map = {};
  header.forEach((h, i) => { const raw = clean(h); if (!("stt" in map) && raw && /^[#№.]+$/.test(raw)){ map.stt = i; used.add(i); } });
  for (const pass of [0, 1]) for (const [field, list] of Object.entries(aliases)){
    if (field in map) continue;
    outer: for (const a of list) for (let i = 0; i < keys.length; i++){
      const k = keys[i]; if (used.has(i) || !k) continue;
      if (pass === 0 ? k === a : (k.includes(a) || a.includes(k))){ map[field] = i; used.add(i); break outer; }
    }
  }
  return map;
}
function findHeader(rows, aliases){
  let best = 0, bestScore = -1;
  for (let i = 0; i < Math.min(12, rows.length); i++){
    const keys = (rows[i] || []).map(looseKey);
    let s = 0;
    for (const list of Object.values(aliases)) if (list.some(a => keys.some(k => k === a || (k && k.startsWith(a + " "))))) s++;
    if (s > bestScore){ best = i; bestScore = s; }
  }
  return best;
}
const isHttp = s => /^https?:\/\//i.test(s);
function parseTable(rows, kind){
  const aliases = kind === "plan" ? PLAN_ALIASES : DEP_ALIASES;
  rows = rows.filter(r => Array.isArray(r));
  if (!rows.length) return {error: "Không đọc được dòng nào."};
  const h = findHeader(rows, aliases), map = mapColumns(rows[h].map(x => String(x ?? "")), aliases);
  const need = kind === "plan" ? "target_url" : "article_url";
  if (!(need in map)) return {error: kind === "plan"
    ? "Không tìm thấy cột URL đích. Dòng tiêu đề cần có cột tên kiểu “URL đích” hoặc “Link đích”."
    : "Không tìm thấy cột link bài báo. Dòng tiêu đề cần có cột tên kiểu “LINK” hoặc “Link báo”."};
  const cell = (r, f) => { if (!(f in map)) return ""; let v = clean(r[map[f]]); if (/^-?\d+\.0$/.test(v)) v = v.slice(0, -2); return v; };
  const out = [];
  for (let i = h + 1; i < rows.length; i++){
    const r = rows[i] || [];
    if (kind === "plan"){
      const url = cell(r, "target_url"); if (!isHttp(url)) continue;
      const q = parseInt(cell(r, "qty").replace(",", "."), 10), df = looseKey(cell(r, "dofollow"));
      out.push({stt: cell(r, "stt") || String(out.length + 1), desc_before: cell(r, "desc_before"), keyword: cell(r, "keyword"),
        desc_after: cell(r, "desc_after"), dofollow: !["0", "khong", "no", "n", "false", "nofollow", "no follow"].includes(df),
        target_url: url, qty: q > 0 ? q : 1});
    } else {
      const url = cell(r, "article_url"); if (!isHttp(url)) continue;
      out.push({stt: cell(r, "stt") || String(out.length + 1), article_url: url, anchor_hint: cell(r, "anchor_hint"), target_url_hint: cell(r, "target_url_hint")});
    }
  }
  if (!out.length) return {error: kind === "plan" ? "Không có dòng nào có URL đích bắt đầu bằng http." : "Không có dòng nào có link bắt đầu bằng http."};
  return {rows: out, map, header: rows[h]};
}
function sheetRows(wb){ const ws = wb.Sheets[wb.SheetNames[0]]; return XLSX.utils.sheet_to_json(ws, {header: 1, raw: false, defval: ""}); }
async function rowsFromFile(file){
  const buf = await file.arrayBuffer();
  if (/\.(csv|tsv|txt)$/i.test(file.name)) return sheetRows(XLSX.read(new TextDecoder("utf-8").decode(buf), {type: "string", raw: true}));
  return sheetRows(XLSX.read(buf, {type: "array"}));
}
function rowsFromText(text){
  if (text.includes("\t")) return sheetRows(XLSX.read(text, {type: "string", raw: true, FS: "\t"}));
  const lines = text.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  if (lines.length && lines.every(isHttp)) return [["LINK"], ...lines.map(l => [l])];
  return sheetRows(XLSX.read(text, {type: "string", raw: true}));
}

/* ========================================================== cau hinh === */
const cleanDomain = v => clean(v).toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/[\/?#].*$/, "");
const splitList = s => String(s || "").split(/[\n,;]+/).map(clean).filter(Boolean);
const ADV_DEFAULT = {workers: 8, timeout: 25, noLinkRetryDelay: 2, toxic: TL.DEFAULT_TOXIC.slice()};
const advCfg = () => ({...ADV_DEFAULT, ...LS.get("tlc.adv", {})});
const domainCfgs = () => LS.get("tlc.domains", {});
function saveDomainCfg(domain, c){ const all = domainCfgs(); all[domain] = {...c, savedAt: new Date().toISOString()}; LS.set("tlc.domains", all); }

/* ============================================================ trang thai === */
const S = {jobs: [], current: null, view: "loading", tab: "links", filter: "ALL", q: "", results: {}, sel: {},
  form: {plan: null, dep: null, planName: "", depName: "", name: "", busy: false}, run: null, sug: {seq: 0, busy: false, note: "", key: ""}};

const ACT = {
  "GIỮ": {cls: "good", seg: "seg-good"}, "XÓA LINK": {cls: "bad", seg: "seg-bad"}, "KIỂM TRA LẠI": {cls: "info", seg: "seg-info"},
  "BỎ DÒNG TRÙNG": {cls: "", seg: "seg-mute"}, "BÙ": {cls: "violet", seg: "seg-violet"},
};
const ACT_ORDER = ["XÓA LINK", "KIỂM TRA LẠI", "BỎ DÒNG TRÙNG", "GIỮ"];
const STATUS = {
  running: {text: "Đang chạy", cls: "warn"}, paused: {text: "Tạm dừng", cls: "info"},
  done: {text: "Xong", cls: "good"}, error: {text: "Lỗi", cls: "bad"},
};
const actPill = a => el("span", {class: "pill " + ((ACT[a] || {}).cls || "")}, a || "—");

/* ======================================================= danh sach luot === */
async function loadJobs(){
  S.jobs = (await DB.all("jobs")).sort((a, b) => String(b.createdAt || "").localeCompare(String(a.createdAt || "")));
}
function renderRail(){
  const ul = $("runs"); ul.replaceChildren();
  for (const j of S.jobs){
    const st = STATUS[j.status] || STATUS.paused;
    const busy = j.status === "running" || (j.recheck && j.recheck.status === "running");
    const meta = [fmtDate(j.createdAt), j.deployedCount != null ? j.deployedCount + " link" : null, j.imported ? "mở từ file" : null].filter(Boolean).join(" · ");
    ul.append(el("li", null, el("button", {class: "run", type: "button", "aria-current": S.view === "job" && S.current === j.id ? "true" : null, onclick: () => openJob(j.id)},
      el("div", {class: "run-name"}, el("span", null, j.name || "Lượt chưa đặt tên"),
        el("span", {class: "pill " + st.cls}, busy ? el("i", {class: "dot pulse"}) : null, j.recheck && j.recheck.status === "running" ? "Đang kiểm tra lại" : st.text)),
      el("div", {class: "run-meta"}, meta))));
  }
  $("rail-note").textContent = S.view === "loading" ? "Đang tải danh sách…" : S.jobs.length ? "" : "Chưa có lượt kiểm tra nào.";
  $("runs-count").textContent = S.jobs.length ? "(" + S.jobs.length + ")" : "";
}
/* menu "Cac luot kiem tra" tren thanh tren cung */
function setRunsMenu(open){
  $("runs-panel").hidden = !open; $("btn-runs").setAttribute("aria-expanded", open ? "true" : "false");
}
$("btn-runs").addEventListener("click", e => { e.stopPropagation(); setRunsMenu($("runs-panel").hidden); });
document.addEventListener("click", e => { if (!$("runs-panel").hidden && !e.target.closest(".runs-menu")) setRunsMenu(false); });
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  if (!$("runs-panel").hidden){ setRunsMenu(false); $("btn-runs").focus(); }
  else if (S.focus){ S.focus = false; const r = document.querySelector(".results"); if (r) r.classList.remove("focus"); const b = $("btn-focus"); if (b) b.textContent = "⛶ Phóng to bảng"; }
});

/* ======================================================= dieu huong ===== */
function go(){
  const v = $("view");
  v.className = "wrap" + (S.view === "job" ? " full" : "");
  if (S.view === "new") v.replaceChildren(...viewNew().filter(Boolean));
  else if (S.view === "job") v.replaceChildren(...viewJob().filter(Boolean));
  else v.replaceChildren(el("div", {class: "card empty"}, "Đang tải…"));
  renderRail();
}
function openJob(id){ setRunsMenu(false); S.view = "job"; S.current = id; S.tab = "links"; S.filter = "ALL"; S.q = ""; try { history.replaceState(null, "", "#luot-" + id); } catch {} ensureResults(id); go(); $("view").parentElement.scrollTop = 0; }
function openNew(){ setRunsMenu(false); S.focus = false; S.view = "new"; S.current = null; try { history.replaceState(null, "", "#moi"); } catch {} go(); }
$("btn-new").addEventListener("click", openNew);

/* ====================================================== man hinh tao moi === */
function sourceBox(kind){
  const f = S.form, key = kind === "plan" ? "plan" : "dep", nameKey = kind === "plan" ? "planName" : "depName";
  const title = kind === "plan" ? "1. Kế hoạch đã gửi đối tác" : "2. Danh sách link đối tác đã đi";
  const need = kind === "plan" ? "Cần cột URL đích và Từ khóa. Có thể kèm Mô tả trước, Mô tả sau, Dofollow, Số link."
                               : "Cần cột LINK (bài báo). Nên kèm cột QUẢNG CÁO là anchor đã đi.";
  const fileIn = el("input", {type: "file", id: "file-" + kind, accept: ".xlsx,.xls,.csv,.tsv,.txt", hidden: true,
    onchange: async e => { const file = e.target.files[0]; if (file) await take(file); e.target.value = ""; }});
  const ta = el("textarea", {id: "paste-" + kind, rows: 4, placeholder: "Hoặc bôi đen cả bảng trong Google Sheets / Excel (gồm dòng tiêu đề), Ctrl+C rồi dán vào đây"});
  ta.addEventListener("input", () => { const t = ta.value; if (!t.trim()){ f[key] = null; refresh(); return; }
    try { f[key] = parseTable(rowsFromText(t), kind); f[nameKey] = "dán từ bảng tính"; } catch { f[key] = {error: "Không đọc được nội dung đã dán."}; } refresh(); });
  async function take(file){
    try { f[key] = parseTable(await rowsFromFile(file), kind); f[nameKey] = file.name; ta.value = ""; }
    catch { f[key] = {error: "Không đọc được file. Hãy dùng .xlsx hoặc .csv."}; }
    refresh();
  }
  const result = el("div", {class: "parse", id: "parse-" + kind});
  function refresh(){ result.replaceChildren(...parseSummary(kind)); updateSubmit(); }
  const box = el("div", {class: "drop",
    ondragover: e => { e.preventDefault(); box.classList.add("over"); },
    ondragleave: () => box.classList.remove("over"),
    ondrop: async e => { e.preventDefault(); box.classList.remove("over"); const file = e.dataTransfer.files[0]; if (file) await take(file); }},
    el("div", {class: "drop-head"}, el("span", {class: "lbl"}, title), el("span", {class: "hint"}, need)),
    el("div", {class: "drop-actions"}, el("button", {class: "btn", type: "button", onclick: () => fileIn.click()}, "Chọn file .xlsx / .csv"),
      el("span", {class: "hint"}, "hoặc kéo-thả file vào khung này"), fileIn),
    ta, result);
  setTimeout(refresh, 0);
  return box;
}
function parseSummary(kind){
  const p = kind === "plan" ? S.form.plan : S.form.dep;
  if (!p) return [];
  if (p.error) return [el("span", {class: "err"}, p.error)];
  const rows = p.rows, out = [];
  if (kind === "plan"){
    const total = rows.reduce((a, r) => a + r.qty, 0), urls = new Set(rows.map(r => r.target_url)).size;
    out.push(el("span", {class: "ok"}, `Đọc được ${rows.length} dòng kế hoạch, tổng ${total} link, ${urls} URL đích.`));
  } else {
    const doms = new Set(rows.map(r => hostOf(r.article_url))).size, noAnchor = rows.filter(r => !r.anchor_hint).length;
    out.push(el("span", {class: "ok"}, `Đọc được ${rows.length} link trên ${doms} đầu báo.`));
    if (noAnchor) out.push(el("span", {class: "hint"}, `${noAnchor} dòng không có anchor: công cụ sẽ tự lấy link đầu tiên tìm thấy trên bài.`));
  }
  out.push(el("div", {class: "maps"}, Object.keys(p.map).map(k => el("span", null, `${FIELD_LABEL[k] || k} ← “${clean(p.header[p.map[k]])}”`))));
  const cols = kind === "plan" ? ["stt", "desc_before", "keyword", "desc_after", "target_url", "qty"] : ["stt", "article_url", "anchor_hint"];
  out.push(el("div", {class: "preview"}, el("table", null,
    el("thead", null, el("tr", null, cols.map(c => el("th", null, FIELD_LABEL[c])))),
    el("tbody", null, rows.slice(0, 4).map(r => el("tr", null, cols.map(c => el("td", {class: /url/.test(c) ? "mono" : null}, String(r[c] ?? ""))))),
      rows.length > 4 ? el("tr", null, el("td", {colspan: cols.length, class: "hint"}, `… và ${rows.length - 4} dòng nữa`)) : null))));
  if (kind === "dep" && S.form.plan && S.form.plan.rows){
    const kw = new Set(S.form.plan.rows.map(r => looseKey(r.keyword)));
    const withA = rows.filter(r => r.anchor_hint), hit = withA.filter(r => kw.has(looseKey(r.anchor_hint))).length;
    if (withA.length) out.push(el("span", {class: "hint"}, `Đối chiếu nhanh: ${hit}/${withA.length} anchor trùng nguyên văn một từ khóa trong kế hoạch` + (hit < withA.length ? `, ${withA.length - hit} anchor khác sẽ được so khớp gần đúng khi chạy.` : ".")));
  }
  return out;
}
function updateSubmit(){
  const d = $("target-domain");
  if (d && !d.dataset.touched && S.form.plan && S.form.plan.rows && !clean(d.value)){
    const c = {}; S.form.plan.rows.forEach(r => { const h = TL.registrableDomain(r.target_url); c[h] = (c[h] || 0) + 1; });
    d.value = Object.keys(c).sort((a, b2) => c[b2] - c[a])[0] || "";
  }
  refreshTopics();
  const b = $("btn-submit"); if (!b) return;
  const f = S.form, dom = d ? cleanDomain(d.value) : "";
  const running = !!S.run;
  b.disabled = !(f.plan && f.plan.rows && f.dep && f.dep.rows && !f.busy && /\./.test(dom)) || running;
  const h = $("submit-hint");
  if (h) h.textContent = running ? "Đang chạy một lượt khác, hãy chờ lượt đó xong." : !/\./.test(dom) ? "Nhập domain website kiểm tra để bắt đầu."
    : !(f.plan && f.plan.rows) || !(f.dep && f.dep.rows) ? "Dán hoặc chọn file kế hoạch và danh sách link đối tác."
    : `Khoảng ${Math.max(1, Math.round(f.dep.rows.length * 1.3 / 60))} phút cho ${f.dep.rows.length} link. Giữ tab này mở trong lúc chạy (có thể chuyển sang tab khác).`;
}
/* Tu dien 2 o tu khoa khi domain / ke hoach doi: uu tien bo tu khoa da luu cho domain, khong co thi doc website de goi y. */
function refreshTopics(force){
  const core = $("cfg-core"), rel = $("cfg-related"), d = $("target-domain"); if (!core || !rel || !d) return;
  const dom = TL.registrableDomain(cleanDomain(d.value));
  const key = dom + "|" + (S.form.plan && S.form.plan.rows ? S.form.plan.rows.length : 0);
  if (!force && S.sug.key === key) return;
  S.sug.key = key;
  const note = $("topic-note");
  const saved = domainCfgs()[dom];
  if (!force && saved && (saved.topicCore || []).length){
    if (!core.dataset.touched) core.value = saved.topicCore.join("\n");
    if (!rel.dataset.touched) rel.value = (saved.topicRelated || []).join("\n");
    if (saved.overTolerance != null) $("cfg-tol").value = saved.overTolerance;
    if (saved.checkScope != null) $("cfg-scope").checked = !!saved.checkScope;
    if (note) note.textContent = `Đã điền bộ từ khóa bạn dùng cho ${dom} lần trước (${fmtDate(saved.savedAt)}). Bấm “Gợi ý lại từ khóa” nếu muốn đọc lại website.`;
    return;
  }
  if (!dom || !/\./.test(dom)){ if (note) note.textContent = "Nhập domain để tự điền từ khóa."; return; }
  const seq = ++S.sug.seq;
  S.sug.busy = true;
  if (note) note.replaceChildren(el("span", {class: "spin"}), `Đang đọc website ${dom} để gợi ý từ khóa…`);
  const fetchText = (() => { const f = TL.browserFetch(null); return u => f(u, 15000); })();
  TLSuggest.suggest({domain: dom, planRows: S.form.plan && S.form.plan.rows, fetchText}).then(sug => {
    if (seq !== S.sug.seq || !$("cfg-core")) return;
    if (force || !core.dataset.touched) core.value = sug.core.join("\n");
    if (force || !rel.dataset.touched) rel.value = sug.related.join("\n");
    if ($("topic-note")) $("topic-note").textContent = sug.note;
  }).catch(() => { if (seq === S.sug.seq && $("topic-note")) $("topic-note").textContent = "Chưa gợi ý được từ khóa. Hãy tự nhập, mỗi dòng một từ khóa."; })
    .finally(() => { if (seq === S.sug.seq) S.sug.busy = false; });
}
function viewNew(){
  const adv = advCfg();
  let timer;
  const topicBox = (id, label, hint) => el("div", {class: "field"}, el("label", {for: id}, label),
    el("textarea", {id, rows: 7, oninput: e => e.target.dataset.touched = "1"}), el("span", {class: "hint"}, hint));
  S.sug.key = "";
  setTimeout(() => refreshTopics(), 0);
  const num = (id, label, val, min, max, hint) => el("div", {class: "field"}, el("label", {for: id}, label),
    el("input", {type: "number", id, min, max, value: val}), hint ? el("span", {class: "hint"}, hint) : null);
  return [
    el("div", {class: "page-head"}, el("div", null, el("h2", null, "Lượt kiểm tra mới"),
      el("p", null, "Đưa vào kế hoạch đã gửi đối tác và danh sách link đối tác báo đã đi. Công cụ mở từng bài báo, tìm mọi link về domain kiểm tra, đề xuất giữ hoặc xóa link, rồi lập danh sách link báo cần xóa và textlink cần bù."))),
    el("div", {class: "card card-pad"}, el("div", {class: "form-grid"},
      el("div", {class: "field"}, el("label", {for: "job-name"}, "Tên lượt kiểm tra"),
        el("input", {type: "text", id: "job-name", maxlength: 80, placeholder: "Ví dụ: Tech South – đợt textlink tháng 12", value: S.form.name, oninput: e => S.form.name = e.target.value})),
      el("div", {class: "field"}, el("label", {for: "target-domain"}, "Domain website kiểm tra"),
        el("input", {type: "text", id: "target-domain", placeholder: "vd: techsouth.vn", autocomplete: "off",
          oninput: e => { e.target.dataset.touched = "1"; clearTimeout(timer); timer = setTimeout(updateSubmit, 700); }}),
        el("span", {class: "hint"}, "Công cụ tìm mọi link trỏ về domain này trên bài, kể cả link khác với link đối tác báo.")))),
    el("div", {class: "form-grid"}, sourceBox("plan"), sourceBox("dep")),
    el("div", {class: "card card-pad"},
      el("h3", null, "Cấu hình kiểm tra"),
      el("p", {class: "hint", id: "topic-note", style: "margin:4px 0 0"}, "Nhập domain để tự điền từ khóa."),
      el("div", {class: "cfg-grid"},
        topicBox("cfg-core", "Từ khóa chủ đề lõi", "Mỗi dòng một từ khóa. Bài nhắc các từ này trong tiêu đề, nội dung hoặc chuyên mục là khớp chủ đề."),
        topicBox("cfg-related", "Từ khóa cùng ngành", "Mỗi dòng một từ khóa, có trọng số thấp hơn từ khóa lõi."),
        el("div", {class: "field"}, el("label", {for: "cfg-tol"}, "Số link dư được chấp nhận mỗi anchor"),
          el("input", {type: "number", id: "cfg-tol", min: 0, max: 50, value: 3}),
          el("span", {class: "hint"}, "Dư nhiều hơn số này thì đề nghị xóa bớt link chất lượng thấp."),
          el("button", {class: "btn ghost", type: "button", style: "margin-top:10px;align-self:flex-start", onclick: () => {
            $("cfg-core").dataset.touched = ""; $("cfg-related").dataset.touched = ""; refreshTopics(true); }}, "Gợi ý lại từ khóa"))),
      el("div", {class: "checks"},
        el("label", null, el("input", {type: "checkbox", id: "cfg-scope", checked: true}), "Dò phạm vi lặp (link có bị nhân bản ra nhiều trang không)")),
      el("p", {class: "hint", style: "margin:8px 0 0"}, "Công cụ luôn mở thử từng link đích để phát hiện trang đích lỗi hoặc chuyển hướng."),
      el("details", {class: "adv"}, el("summary", null, "Nâng cao"),
        el("div", {class: "adv-grid"},
          num("adv-workers", "Số bài tải cùng lúc", adv.workers, 1, 16, "Giảm xuống nếu mạng chậm hoặc nhiều bài báo lỗi kết nối."),
          num("adv-timeout", "Thời gian chờ mỗi bài (giây)", adv.timeout, 5, 120, null),
          num("adv-retry", "Chờ trước khi tải lại bài không thấy link (giây)", adv.noLinkRetryDelay, 0, 30, "Một số báo đổi khối textlink giữa các lần tải.")),
        el("div", {class: "field", style: "margin-top:12px"}, el("label", {for: "adv-toxic"}, "Từ khóa chủ đề cấm"),
          el("textarea", {id: "adv-toxic", rows: 3}, adv.toxic.join("\n")), el("span", {class: "hint"}, "Bài nhắc các từ này trong tiêu đề, hoặc từ 3 lần trong thân bài, bị đề xuất xóa link."))),
      el("div", {class: "cfg-tools"},
        el("button", {class: "btn ghost", type: "button", onclick: exportConfig}, "Xuất cấu hình ra file"),
        el("button", {class: "btn ghost", type: "button", onclick: () => $("file-cfg").click()}, "Nhập cấu hình từ file"),
        el("input", {type: "file", id: "file-cfg", accept: ".json", hidden: true, onchange: importConfig}),
        el("span", {class: "hint"}, "Dùng để chia sẻ bộ từ khóa từng domain cho cả nhóm."))),
    el("div", {class: "submit-row"},
      el("button", {class: "btn primary", id: "btn-submit", type: "button", disabled: true, onclick: submitJob}, "Bắt đầu kiểm tra"),
      el("span", {class: "hint", id: "submit-hint"}, "Nhập domain website kiểm tra để bắt đầu.")),
  ];
}
function readCfg(){
  const adv = {workers: Math.min(16, Math.max(1, parseInt($("adv-workers").value, 10) || 8)), timeout: Math.min(120, Math.max(5, parseInt($("adv-timeout").value, 10) || 25)),
    noLinkRetryDelay: Math.min(30, Math.max(0, parseFloat($("adv-retry").value) || 0)), toxic: splitList($("adv-toxic").value)};
  LS.set("tlc.adv", adv);
  const dom = TL.registrableDomain(cleanDomain($("target-domain").value));
  const c = {topicCore: splitList($("cfg-core").value), topicRelated: splitList($("cfg-related").value),
    overTolerance: Math.max(0, parseInt($("cfg-tol").value, 10) || 0), checkScope: $("cfg-scope").checked};
  saveDomainCfg(dom, c);
  return {...c, targetDomain: dom, topicToxic: adv.toxic, http: {workers: adv.workers, timeout: adv.timeout, noLinkRetryDelay: adv.noLinkRetryDelay}};
}
function exportConfig(){
  const data = {type: "textlink-config", version: 1, exportedAt: new Date().toISOString(), advanced: advCfg(), domains: domainCfgs()};
  const d = $("target-domain") ? TL.registrableDomain(cleanDomain($("target-domain").value)) : "";
  if (d && $("cfg-core")) data.domains[d] = {topicCore: splitList($("cfg-core").value), topicRelated: splitList($("cfg-related").value),
    overTolerance: Math.max(0, parseInt($("cfg-tol").value, 10) || 0), checkScope: $("cfg-scope").checked, savedAt: new Date().toISOString()};
  saveFile("cau-hinh-textlink-" + new Date().toISOString().slice(0, 10) + ".json", new Blob([JSON.stringify(data, null, 1)], {type: "application/json"}));
  toast(`Đã xuất cấu hình của ${Object.keys(data.domains).length} domain.`);
}
async function importConfig(e){
  const file = e.target.files[0]; e.target.value = ""; if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    if (!data || data.type !== "textlink-config") throw new Error();
    const all = domainCfgs(); let n = 0;
    for (const [d, c] of Object.entries(data.domains || {})) if (c && Array.isArray(c.topicCore)){ all[TL.registrableDomain(d)] = c; n++; }
    LS.set("tlc.domains", all);
    if (data.advanced) LS.set("tlc.adv", {...ADV_DEFAULT, ...data.advanced});
    toast(`Đã nhập cấu hình của ${n} domain.`);
    S.sug.key = ""; if (S.view === "new"){ const keep = {...S.form}; go(); S.form = keep; }
  } catch { toast("File không phải cấu hình của công cụ này."); }
}
async function submitJob(ev){
  const f = S.form; if (!f.plan?.rows || !f.dep?.rows || f.busy || S.run) return;
  const btn = ev.currentTarget; f.busy = true; btn.disabled = true;
  const id = "j" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const config = readCfg(), name = clean(f.name) || ("Lượt " + new Date().toLocaleDateString("vi-VN"));
  const job = {id, name, status: "running", createdAt: new Date().toISOString(), config, targetDomain: config.targetDomain,
    planName: f.planName, deployedName: f.depName, planCount: f.plan.rows.length, planTotal: f.plan.rows.reduce((a, r) => a + r.qty, 0), deployedCount: f.dep.rows.length,
    progress: {phase: "fetch", done: 0, total: new Set(f.dep.rows.map(r => r.article_url)).size}};
  await DB.put("inputs", {id, plan: f.plan.rows, deployed: f.dep.rows});
  await DB.put("jobs", job);
  S.form = {plan: null, dep: null, planName: "", depName: "", name: "", busy: false};
  S.jobs.unshift(job);
  openJob(id);
  startRun(job);
}

/* ============================================================ chay luot === */
const REDIRECTS = new Map();
try {
  if (typeof chrome !== "undefined" && chrome.webRequest && chrome.webRequest.onBeforeRedirect)
    chrome.webRequest.onBeforeRedirect.addListener(d => {
      if (d.initiator && !String(d.initiator).startsWith(location.origin)) return;
      if (REDIRECTS.size > 20000) REDIRECTS.clear();
      REDIRECTS.set(d.url, {code: d.statusCode, to: d.redirectUrl});
    }, {urls: ["<all_urls>"]});
} catch {}

async function saveJob(job){ await DB.put("jobs", job); const i = S.jobs.findIndex(j => j.id === job.id); if (i >= 0) S.jobs[i] = job; else S.jobs.unshift(job); }
let progTimer = 0;
async function startRun(job, recheckUrls){
  if (S.run){ toast("Đang chạy một lượt khác, hãy chờ lượt đó xong."); return; }
  const input = await DB.get("inputs", job.id);
  if (!input){ toast("Không còn dữ liệu đầu vào của lượt này."); return; }
  const stateRec = await DB.get("states", job.id);
  const state = stateRec ? stateRec.state : {};
  const ctl = new AbortController();
  const isRecheck = Array.isArray(recheckUrls);
  S.run = {id: job.id, ctl, recheck: isRecheck};
  if (isRecheck){ job.recheck = {status: "running", urls: recheckUrls, count: recheckUrls.length, requestedAt: new Date().toISOString(), progress: null}; }
  else { job.status = "running"; job.error = ""; }
  await saveJob(job);
  go();
  const prevActions = isRecheck && S.results[job.id] ? new Map(S.results[job.id].checks.map(c => [c.url, c.action])) : null;
  try {
    const res = await TL.runJob({plan: input.plan, deployed: input.deployed, config: job.config, state, recheck: recheckUrls, overrides: job.overrides || {}, signal: ctl.signal, redirectLog: REDIRECTS,
      onProgress: p => { if (isRecheck) job.recheck.progress = p; else job.progress = p; const now = performance.now(); if (now - progTimer > 250 || p.done === p.total){ progTimer = now; paintProgress(job); } },
      onCheckpoint: async st => { await DB.put("states", {id: job.id, state: st}); }});
    await DB.put("results", {id: job.id, checks: res.checks, meta: res.meta});
    S.results[job.id] = {checks: res.checks, meta: res.meta};
    delete S.sel[job.id];
    job.summary = res.summary; job.conclusions = res.conclusions; job.targetDomain = res.targetDomain; job.finishedAt = new Date().toISOString();
    job.status = "done"; job.progress = null;
    if (isRecheck){
      const set = new Set(recheckUrls);
      const changes = res.checks.filter(c => set.has(c.url) && prevActions && prevActions.get(c.url) !== c.action).map(c => ({url: c.url, before: prevActions.get(c.url) || "", after: c.action}));
      job.recheck = {status: "done", count: recheckUrls.length, finishedAt: job.finishedAt, changes, stillManual: res.checks.filter(c => set.has(c.url) && c.action === "KIỂM TRA LẠI").length};
      toast(`Đã kiểm tra lại xong ${recheckUrls.length} link báo.`);
    } else toast(`Lượt “${job.name}” đã chạy xong.`);
  } catch (e){
    if (e && e.name === "AbortError"){
      if (isRecheck) job.recheck = {status: "stopped", count: recheckUrls.length};
      else job.status = "paused";
      toast("Đã dừng. Các bài đã kiểm tra được giữ lại.");
    } else {
      if (isRecheck) job.recheck = {status: "error", count: recheckUrls.length, error: String(e && e.message || e)};
      else { job.status = "error"; job.error = String((e && e.message) || e); }
    }
  }
  S.run = null;
  await saveJob(job);
  if (S.view === "job" && S.current === job.id) go(); else { renderRail(); if (S.view === "new") updateSubmit(); }
}
/* ------------------------------------------------- chinh tay de xuat Giu/Xoa --- */
/* Tinh lai ket qua tu du lieu da tai (khong mo lai bai bao) theo cac quyet dinh chinh tay trong job.overrides. */
let applying = null;
async function applyOverrides(job, opts){
  opts = opts || {};
  if (S.run){ toast("Đang chạy kiểm tra, hãy chờ xong rồi chỉnh tay."); return false; }
  const [input, stateRec] = await Promise.all([DB.get("inputs", job.id), DB.get("states", job.id)]);
  if (!input || !stateRec){ if (!opts.quiet) toast("Lượt này không còn dữ liệu đã tải nên không tính lại được."); return false; }
  const view = $("view").parentElement, wrap = document.querySelector(".table-wrap.tall");
  const pos = {top: view.scrollTop, wTop: wrap ? wrap.scrollTop : 0, wLeft: wrap ? wrap.scrollLeft : 0};
  const run = (async () => {
    const res = await TL.runJob({plan: input.plan, deployed: input.deployed, config: job.config, state: stateRec.state, overrides: job.overrides || {}, redirectLog: REDIRECTS});
    await DB.put("results", {id: job.id, checks: res.checks, meta: res.meta});
    S.results[job.id] = {checks: res.checks, meta: res.meta};
    job.summary = res.summary; job.conclusions = res.conclusions; job.editedAt = new Date().toISOString();
    await saveJob(job);
  })();
  applying = run;
  try { await run; } catch (e){ if (!opts.quiet) toast("Chưa tính lại được: " + ((e && e.message) || e)); return false; } finally { applying = null; }
  if (S.view === "job" && S.current === job.id){
    go();
    view.scrollTop = pos.top;
    const w2 = document.querySelector(".table-wrap.tall"); if (w2){ w2.scrollTop = pos.wTop; w2.scrollLeft = pos.wLeft; }
  }
  return true;
}
async function setOverride(job, c, action, note){
  if (!c.key) return;
  if (applying) await applying.catch(() => {});
  const ov = Object.assign({}, job.overrides || {});
  const before = ov[c.key];
  if (!action) delete ov[c.key];
  else ov[c.key] = {action, note: note != null ? note : (before && before.note) || "", at: new Date().toISOString(), url: c.url};
  job.overrides = ov;
  const ok = await applyOverrides(job);
  if (!ok){ if (before) ov[c.key] = before; else delete ov[c.key]; job.overrides = ov; await saveJob(job); return; }
  if (note == null) toast(action ? `Đã chuyển link STT ${c.stt} sang ${action}. Danh sách gửi đối tác đã cập nhật.` : `Link STT ${c.stt} quay về đề xuất của công cụ.`);
}
function actionCell(c, job){
  const pill = actPill(c.action);
  if (!job || !c.key || c.action === "BỎ DÒNG TRÙNG" || job.status !== "done") return pill;
  const cur = (job.overrides || {})[c.key];
  const busy = !!S.run;
  const sel = el("select", {class: "ovr", "aria-label": "Chỉnh tay đề xuất cho link STT " + c.stt, disabled: busy ? true : null, title: busy ? "Đang chạy kiểm tra" : null},
    el("option", {value: "", selected: cur ? null : true}, cur ? `Theo công cụ (${c.auto})` : "Đổi đề xuất…"),
    ["GIỮ", "XÓA LINK"].map(a => el("option", {value: a, selected: cur && cur.action === a ? true : null}, a)));
  sel.addEventListener("change", () => { sel.disabled = true; setOverride(job, c, sel.value || null); });
  const out = el("div", {class: "act-cell"}, el("div", {class: "act-top"}, pill, c.manual ? el("span", {class: "tag-manual"}, "chỉnh tay") : null), sel);
  if (c.manual){
    if (c.auto && c.auto !== c.action) out.append(el("div", {class: "sub"}, "Công cụ đề xuất: " + c.auto));
    const note = el("input", {class: "ovr-note", type: "text", value: c.manualNote || "", maxlength: "300",
      placeholder: c.action === "XÓA LINK" ? "Lý do gửi đối tác (không bắt buộc)" : "Ghi chú (không bắt buộc)", "aria-label": "Lý do chỉnh tay cho link STT " + c.stt});
    note.addEventListener("change", () => setOverride(job, c, cur ? cur.action : c.action, note.value.trim()).then(() => toast("Đã lưu lý do.")));
    out.append(note);
  }
  return out;
}
const PHASE = {fetch: "Bước 1/2 · Mở từng bài báo, tìm link về site", enrich: "Bước 2/2 · Mở thử link đích, dò phạm vi lặp, kiểm tra chặn index"};
function progressBlock(p, startedAt){
  p = p || {phase: "fetch", done: 0, total: 0};
  const pct = p.total ? Math.round(p.done / p.total * 100) : 0;
  return el("div", {id: "prog"},
    el("div", {class: "prog-meta"}, el("b", {id: "prog-phase"}, PHASE[p.phase] || "Đang chuẩn bị"), el("span", {id: "prog-count", class: "num"}, p.total ? `${p.done}/${p.total} (${pct}%)` : "")),
    el("div", {class: "progress"}, el("i", {id: "prog-bar", style: `width:${pct}%`})),
    el("div", {class: "prog-meta"}, el("span", {id: "prog-url", class: "mono", style: "overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%"}, p.url ? hostOf(p.url) + pathOf(p.url) : "")));
}
function paintProgress(job){
  renderRail();
  if (S.view !== "job" || S.current !== job.id) return;
  const p = (job.recheck && job.recheck.status === "running") ? job.recheck.progress : job.progress;
  if (!p || !$("prog")) return go();
  const pct = p.total ? Math.round(p.done / p.total * 100) : 0;
  $("prog-phase").textContent = PHASE[p.phase] || "";
  $("prog-count").textContent = p.total ? `${p.done}/${p.total} (${pct}%)` : "";
  $("prog-bar").style.width = pct + "%";
  $("prog-url").textContent = p.url ? hostOf(p.url) + pathOf(p.url) : "";
}
window.addEventListener("beforeunload", e => { if (S.run){ e.preventDefault(); e.returnValue = ""; } });

/* ===================================================== ket qua ===== */
async function ensureResults(id){
  if (S.results[id]) return;
  const r = await DB.get("results", id);
  if (r){ S.results[id] = {checks: r.checks, meta: r.meta}; if (S.view === "job" && S.current === id) go(); }
}
function viewJob(){
  const job = S.jobs.find(j => j.id === S.current);
  if (!job) return [el("div", {class: "card empty"}, "Không tìm thấy lượt kiểm tra này. Có thể nó đã bị xóa.")];
  const res = S.results[job.id];
  const head = el("div", {class: "page-head"},
    el("div", null, el("h2", null, job.name || "Lượt kiểm tra"),
      el("p", null, [job.targetDomain ? "Website kiểm tra: " + job.targetDomain : null, fmtDate(job.createdAt) ? "Tạo lúc " + fmtDate(job.createdAt) : null,
        job.imported ? "mở từ file" : null].filter(Boolean).join(" · "))),
    el("div", {class: "actions"},
      job.status === "done" && res ? el("button", {class: "btn", type: "button", onclick: () => downloadReport(job, res)}, "Tải báo cáo Excel") : null,
      job.status === "done" && res ? el("button", {class: "btn ghost", type: "button", onclick: () => exportJob(job)}, "Xuất lượt này") : null,
      S.run && S.run.id === job.id ? null : el("button", {class: "btn ghost danger", type: "button", onclick: e => confirmDelete(job, e.currentTarget)}, "Xóa lượt này")));
  if (job.status === "running" || job.status === "paused") return [head, runningCard(job)];
  if (job.status === "error") return [head, el("div", {class: "banner bad"}, el("div", {class: "grow"}, el("strong", null, "Lượt kiểm tra bị lỗi"), job.error || "Không rõ nguyên nhân."),
    el("button", {class: "btn", type: "button", onclick: () => startRun(job)}, "Chạy lại"))];
  if (!res) return [head, el("div", {class: "card empty"}, "Đang tải kết quả…")];
  if (job.status === "done" && res.checks.length && !("key" in res.checks[0]) && !S.run && !applying && !job._upgraded){ job._upgraded = 1; applyOverrides(job, {quiet: true}); }
  prepareExport(job);
  return [head, recheckBanner(job, res), ...summaryBlock(job, res), tabsBlock(job, res)].filter(Boolean);
}
function runningCard(job){
  const live = S.run && S.run.id === job.id;
  const paused = !live;
  const p = job.progress;
  return el("div", {class: "card card-pad"},
    el("div", {style: "display:flex;gap:10px;align-items:center;flex-wrap:wrap"},
      el("span", {class: "pill " + (paused ? "info" : "warn")}, paused ? null : el("i", {class: "dot pulse"}), paused ? "Tạm dừng" : "Đang chạy"),
      el("h3", null, paused ? "Lượt kiểm tra đang tạm dừng" : `Đang kiểm tra ${job.deployedCount || ""} link báo`)),
    progressBlock(p),
    el("p", {style: "color:var(--ink-2);max-width:72ch;margin:12px 0 0"}, paused
      ? "Các bài đã kiểm tra được giữ lại. Bấm “Tiếp tục” để chạy nốt các bài còn lại."
      : "Giữ tab này mở cho tới khi xong (có thể chuyển sang tab khác làm việc). Nếu lỡ đóng tab, mở lại công cụ và bấm “Tiếp tục”: các bài đã kiểm tra không phải tải lại."),
    el("div", {class: "toolbar", style: "margin-top:12px"},
      live ? el("button", {class: "btn", type: "button", onclick: e => { e.currentTarget.disabled = true; S.run.ctl.abort(); }}, "Tạm dừng")
        : el("button", {class: "btn primary", type: "button", disabled: S.run ? true : null, onclick: () => startRun(job)}, S.run ? "Đang chạy lượt khác…" : "Tiếp tục")));
}
function summaryBlock(job, res){
  const counts = {}; res.checks.forEach(c => counts[c.action] = (counts[c.action] || 0) + 1);
  const total = res.checks.length || 1;
  const groups = ACT_ORDER.map(k => ({name: k, seg: (ACT[k] || {}).seg || "seg-mute", n: counts[k] || 0})).filter(g => g.n);
  return [
    el("div", {class: "card card-pad"}, el("h3", null, "Thống kê link báo · " + res.checks.length + " link"),
      el("div", {class: "bar", role: "img", "aria-label": groups.map(g => g.name + " " + g.n).join(", ")}, groups.map(g => el("i", {class: g.seg, style: "width:" + (g.n / total * 100) + "%"}))),
      el("div", {class: "legend"}, groups.map(g => el("span", null, el("i", {class: g.seg}), g.name + " ", el("b", {class: "num"}, String(g.n)))))),
  ];
}
/* ---------------------------------------------------------- kiem tra lai link --- */
function selOf(job, res){
  if (!S.sel[job.id]) S.sel[job.id] = new Set(res.checks.filter(c => c.action === "KIỂM TRA LẠI").map(c => c.url));
  return S.sel[job.id];
}
function recheckBanner(job, res){
  const rc = job.recheck || null, manual = res.checks.filter(c => c.action === "KIỂM TRA LẠI").length;
  if (rc && rc.status === "running"){
    const live = S.run && S.run.id === job.id;
    return el("div", {class: "banner info"}, el("div", {class: "grow"},
      el("strong", null, `Đang kiểm tra lại ${rc.count || 0} link báo…`), " Kết quả bên dưới là của lần kiểm tra trước; trang tự cập nhật khi xong.", progressBlock(rc.progress)),
      live ? el("button", {class: "btn", type: "button", onclick: e => { e.currentTarget.disabled = true; S.run.ctl.abort(); }}, "Dừng") : null);
  }
  const parts = [];
  if (rc && rc.status === "done"){
    const ch = rc.changes || [];
    parts.push(el("div", null, el("strong", null, `Đã kiểm tra lại ${rc.count || 0} link báo lúc ${fmtDate(rc.finishedAt)}. `),
      ch.length ? `${ch.length} link đổi đề xuất: ` + ch.slice(0, 4).map(x => `${hostOf(x.url)} ${x.before} → ${x.after}`).join("; ") + (ch.length > 4 ? "…" : "") + ". " : "Không link nào đổi đề xuất. ",
      rc.stillManual ? `${rc.stillManual} bài vẫn chưa kiểm tra được: mở các bài này bằng trình duyệt để xác nhận.` : ""));
  }
  if (rc && rc.status === "error") parts.push(el("div", null, el("strong", null, "Kiểm tra lại bị lỗi: "), rc.error || ""));
  if (manual) parts.push(el("div", null, el("strong", null, `${manual} bài chưa kiểm tra được`),
    " (lỗi 5xx, không kết nối hoặc báo chặn công cụ). Chúng đã được tick sẵn ở bảng “Check textlink chi tiết”: bấm “Kiểm tra lại” trước khi gửi đối tác. Nếu các bài này vẫn lỗi, số link cần bù có thể tăng."));
  if (!parts.length) return null;
  return el("div", {class: "banner " + (manual ? "warn" : "info")}, el("div", {class: "grow"}, ...parts),
    manual ? el("button", {class: "btn primary", type: "button", disabled: S.run ? true : null, onclick: () => {
      const set = selOf(job, res); res.checks.filter(c => c.action === "KIỂM TRA LẠI").forEach(c => set.add(c.url));
      submitRecheck(job, [...set]); }}, "Kiểm tra lại") : null);
}
function submitRecheck(job, urls){
  urls = [...new Set(urls)].filter(u => isHttp(u));
  if (!urls.length){ toast("Hãy tick ít nhất một link báo."); return; }
  if (S.run){ toast("Đang chạy một lượt khác, hãy chờ lượt đó xong."); return; }
  S.sel[job.id] = new Set();
  startRun(job, urls);
}
function tabsBlock(job, res){
  const nRem = (res.meta.removals || []).length, tops = res.meta.topups || [], nTop = tops.reduce((a, t) => a + (t.qty || 0), 0);
  const tabs = [["links", "Check textlink chi tiết"], ["plan", "Đối chiếu kế hoạch"],
    ["remove", "Link báo cần xóa" + (nRem ? " (" + nRem + ")" : "")], ["topup", "Textlink cần bù" + (nTop ? " (" + nTop + ")" : "")]];
  if (!tabs.some(t => t[0] === S.tab)) S.tab = "links";
  const body = el("div", {style: "display:flex;flex-direction:column;gap:12px"});
  const draw = () => body.replaceChildren(...(S.tab === "links" ? tabLinks(job, res, draw) : S.tab === "plan" ? tabPlan(res)
    : S.tab === "remove" ? tabRemove(job, res) : tabTopup(job, res)).filter(Boolean));
  const bar = el("div", {class: "tabs", role: "tablist"}, tabs.map(([k, label]) => el("button", {class: "tab", type: "button", role: "tab", "aria-selected": S.tab === k ? "true" : "false",
    onclick: e => { S.tab = k; S.filter = "ALL"; S.q = ""; bar.querySelectorAll(".tab").forEach(b => b.setAttribute("aria-selected", "false")); e.currentTarget.setAttribute("aria-selected", "true"); draw(); }}, label)));
  draw();
  const wrap = el("div", {class: "results" + (S.focus ? " focus" : ""), style: "display:flex;flex-direction:column;gap:12px"});
  const fbtn = el("button", {class: "btn ghost", id: "btn-focus", type: "button", title: "Bảng kết quả chiếm toàn màn hình (bấm Esc để thu nhỏ)",
    onclick: () => { S.focus = !S.focus; wrap.classList.toggle("focus", S.focus); fbtn.textContent = S.focus ? "✕ Thu nhỏ (Esc)" : "⛶ Phóng to bảng"; wrap.scrollTop = 0; }},
    S.focus ? "✕ Thu nhỏ (Esc)" : "⛶ Phóng to bảng");
  wrap.append(el("div", {class: "tabs-row"}, bar, el("div", {style: "padding-bottom:6px"}, fbtn)), body);
  return wrap;
}
const stateCls = v => {
  v = String(v || "");
  if (!v) return null;
  if (/^(200|Có|Đúng|Khớp chủ đề|dofollow$)/.test(v)) return "good";
  if (/^(4|5|Lỗi|Không|nofollow|Redirect lòng vòng)/.test(v) || /sai|không khớp/i.test(v)) return "bad";
  return "warn";
};
const pillOrDash = (v, cls) => v ? el("span", {class: "pill " + (cls === undefined ? stateCls(v) || "" : cls)}, v) : el("span", {class: "sub"}, "—");
const textOrDash = v => v ? v : el("span", {class: "sub"}, "—");
function markAnchor(full, anchor){
  if (!full) return el("span", {class: "sub"}, "—");
  const i = anchor ? full.indexOf(anchor) : -1;
  return i < 0 ? full : el("span", null, full.slice(0, i), el("mark", null, anchor), full.slice(i + anchor.length));
}
const LINK_COLS = [
  ["pick", "", "w-pick sticky s0 c", null],
  ["stt", "STT", "w-stt sticky s1 num c", c => String(c.stt)],
  ["url", "Link báo", "w-url sticky s2", c => el("div", {class: "art"}, el("b", null, c.domain || hostOf(c.url)), safeLink(c.url, pathOf(c.url)))],
  ["http", "Mã HTTP", "c nowrap", c => pillOrDash(c.http)],
  ["hasLink", "Có link về site?", "c nowrap", c => pillOrDash(c.hasLink)],
  ["placement", "Vị trí đặt link", "w-sm", c => textOrDash(c.placement)],
  ["anchorFull", "Anchor thực tế trên trang", "w-long", c => markAnchor(c.anchorFull, c.anchor)],
  ["anchor", "Anchor gắn link", "w-mid", c => c.anchor ? el("b", null, c.anchor) : el("span", {class: "sub"}, "—")],
  ["target", "URL đích", "w-mid", c => c.target ? safeLink(c.target, hostOf(c.target) + pathOf(c.target), "mono") : el("span", {class: "sub"}, "—")],
  ["planOk", "Đúng kế hoạch?", "w-sm", c => c.planOk ? el("div", null, pillOrDash(c.planOk, c.planOk === "Đúng" ? "good" : /kế hoạch$/.test(c.planOk) ? "warn" : "bad"),
    c.planStt !== "" && c.planStt != null ? el("div", {class: "sub"}, "Dòng KH " + c.planStt) : null) : el("span", {class: "sub"}, "—")],
  ["dest", "Trạng thái link đích", "c nowrap", c => pillOrDash(c.dest)],
  ["rel", "Rel", "nowrap", c => pillOrDash(c.rel, /^nofollow/.test(c.rel || "") ? "bad" : /^dofollow/.test(c.rel || "") ? "good" : "warn")],
  ["topic", "Nhận định chủ đề", "nowrap", c => pillOrDash(c.topic)],
  ["issues", "Vấn đề phát hiện", "w-long pre", c => textOrDash(c.issues)],
  ["action", "Đề xuất", "w-act", (c, job) => actionCell(c, job)],
  ["todo", "Việc cần làm", "w-long pre", c => textOrDash(c.todo)],
];
const actionText = c => !c.manual ? c.action : c.action + " (chỉnh tay" + (c.auto && c.auto !== c.action ? ", công cụ đề xuất " + c.auto : "") + (c.manualNote ? ": " + c.manualNote : "") + ")";
const linkRowValues = c => LINK_COLS.filter(x => x[0] !== "pick").map(([k]) => k === "planOk" && c.planOk && c.planStt ? c.planOk + " (dòng KH " + c.planStt + ")" : k === "action" ? actionText(c) : c[k]);
function tabLinks(job, res, redraw){
  const counts = {}; res.checks.forEach(c => counts[c.action] = (counts[c.action] || 0) + 1);
  const q = looseKey(S.q), sel = selOf(job, res);
  const canAsk = !S.run;
  const nManual = res.checks.filter(c => c.manual).length;
  const list = res.checks.filter(c => (S.filter === "ALL" || (S.filter === "MANUAL" ? c.manual : c.action === S.filter)) &&
    (!q || looseKey([c.url, c.newUrl, c.anchorFull, c.anchor, c.target, c.todo, c.issues].join(" ")).includes(q)));
  const chip = (k, label, n) => el("button", {class: "chip", type: "button", "aria-pressed": S.filter === k ? "true" : "false", onclick: () => { S.filter = k; redraw(); }}, label, el("b", {class: "num"}, String(n)));
  const search = el("input", {class: "search", type: "search", id: "q", placeholder: "Tìm theo link, anchor, URL đích…", value: S.q, "aria-label": "Tìm trong danh sách link"});
  search.addEventListener("input", () => { S.q = search.value; const pos = search.selectionStart; redraw(); const n = $("q"); if (n){ n.focus(); try { n.setSelectionRange(pos, pos); } catch {} } });
  const askBtn = el("button", {class: "btn " + (sel.size ? "primary" : ""), type: "button", disabled: !sel.size || !canAsk ? true : null,
    title: S.run ? "Đang chạy một lượt khác" : null, onclick: () => submitRecheck(job, [...sel])}, `Kiểm tra lại ${sel.size} link đã chọn`);
  const syncBtn = () => { askBtn.textContent = `Kiểm tra lại ${sel.size} link đã chọn`; askBtn.disabled = !sel.size || !canAsk; askBtn.className = "btn " + (sel.size ? "primary" : ""); };
  const box = c => { const b = el("input", {type: "checkbox", "aria-label": "Chọn để kiểm tra lại " + c.url, checked: sel.has(c.url) ? true : null, disabled: canAsk ? null : true});
    b.addEventListener("change", () => { b.checked ? sel.add(c.url) : sel.delete(c.url); syncBtn(); }); return b; };
  const tbody = el("tbody", null, list.map(c => el("tr", {class: "row s-" + ((ACT[c.action] || {}).cls || "mute")},
    LINK_COLS.map(([k, , cls, f]) => el("td", {class: cls}, k === "pick" ? box(c) : f(c, job))))));
  if (!list.length) tbody.append(el("tr", null, el("td", {colspan: LINK_COLS.length, class: "empty"}, "Không có link nào khớp bộ lọc.")));
  const allBox = el("input", {type: "checkbox", "aria-label": "Chọn tất cả link đang hiển thị", disabled: canAsk ? null : true,
    checked: list.length && list.every(c => sel.has(c.url)) ? true : null});
  allBox.addEventListener("change", () => { list.forEach(c => allBox.checked ? sel.add(c.url) : sel.delete(c.url)); redraw(); });
  return [
    el("div", {class: "toolbar"}, chip("ALL", "Tất cả", res.checks.length), ACT_ORDER.filter(k => counts[k]).map(k => chip(k, k, counts[k])),
      nManual ? chip("MANUAL", "Chỉnh tay", nManual) : null, search),
    el("div", {class: "toolbar"}, askBtn,
      counts["KIỂM TRA LẠI"] ? el("button", {class: "btn ghost", type: "button", disabled: canAsk ? null : true, onclick: () => {
        res.checks.filter(c => c.action === "KIỂM TRA LẠI").forEach(c => sel.add(c.url)); redraw(); }}, "Chọn các bài KIỂM TRA LẠI") : null,
      sel.size ? el("button", {class: "btn ghost", type: "button", onclick: () => { sel.clear(); redraw(); }}, "Bỏ chọn") : null,
      el("button", {class: "btn", type: "button", style: "margin-left:auto", onclick: () => copyRows([LINK_COLS.filter(x => x[0] !== "pick").map(x => x[1]), ...list.map(linkRowValues)], "link")},
        "Sao chép bảng (" + list.length + " dòng)"),
      el("span", {class: "hint"}, "Tick link báo cần kiểm tra lại (vd. bài lỗi 5xx): công cụ chỉ tải lại các bài này rồi cập nhật danh sách gửi đối tác. Thấy công cụ đánh giá chưa đúng thì đổi ở cột Đề xuất: GIỮ hoặc XÓA LINK; danh sách cần xóa và số link cần bù tính lại ngay.")),
    el("div", {class: "table-wrap tall"}, el("table", {class: "wide"}, el("thead", null, el("tr", null, LINK_COLS.map(([k, label, cls]) =>
      el("th", {class: cls.replace(/\b(pre|num)\b/g, "")}, k === "pick" ? allBox : label)))), tbody)),
    el("p", {class: "hint", style: "margin:0"}, `Hiển thị ${list.length}/${res.checks.length} link, đủ 15 cột như file Excel. Kéo ngang bảng để xem các cột bên phải; cột chọn, STT và Link báo luôn giữ cố định.`),
  ];
}
function tabPlan(res){
  const rows = res.meta.planStats || [];
  const cls = s => /^Thiếu/.test(s) ? "bad" : /– xóa/.test(s) ? "violet" : /^Dư|kiểm tra lại/.test(s) ? "warn" : "good";
  const n = (v, bad) => el("td", {class: "num c"}, v ? el("b", {style: bad ? "color:var(--" + bad + ")" : null}, String(v)) : el("span", {class: "sub"}, "0"));
  const sub = v => v ? v : el("span", {class: "sub"}, "—");
  return [
    el("div", {class: "toolbar"}, el("button", {class: "btn", type: "button", onclick: () => copyRows([PLAN_HEAD, ...rows.map(planRow)], "đối chiếu kế hoạch")}, "Sao chép bảng này")),
    el("div", {class: "table-wrap tall"}, el("table", {class: "wide"}, el("thead", null, el("tr", null, PLAN_HEAD.map((h, i) => el("th", {class: i === 0 || i >= 5 && i <= 10 ? "c" : null}, h)))),
    el("tbody", null, rows.map(r => el("tr", null,
      el("td", {class: "num c"}, String(r.stt)), el("td", {class: "w-sm"}, sub(r.before)), el("td", {class: "w-mid"}, el("b", null, r.keyword)), el("td", {class: "w-sm"}, sub(r.after)),
      el("td", {class: "w-mid"}, safeLink(r.target, hostOf(r.target) + pathOf(r.target), "mono")),
      el("td", {class: "num c"}, String(r.qty)), el("td", {class: "num c"}, String(r.actual ?? 0)), el("td", {class: "num c"}, el("b", null, String(r.valid ?? 0))),
      n(r.remove, "bad"), n(r.shortage, "bad"), n(r.surplus, "violet"),
      el("td", {class: "w-mid"}, el("span", {class: "pill " + cls(r.status)}, r.status))))))),
    el("p", {class: "hint", style: "margin:0"}, "Thực tế: số link đối tác đã đi cho anchor này. Hợp lệ: số link được giữ. Thiếu = Kế hoạch − Hợp lệ (đối tác cần bù). Dư vượt ngưỡng thì đề nghị xóa bớt.")];
}
const PLAN_HEAD = ["STT", "Mô tả trước", "Từ khóa", "Mô tả sau", "URL đích", "Kế hoạch", "Thực tế", "Hợp lệ", "Xóa", "Thiếu", "Dư", "Kết luận"];
const planRow = r => [r.stt, r.before, r.keyword, r.after, r.target, r.qty, r.actual, r.valid, r.remove, r.shortage, r.surplus, r.status];
const REM_HEAD = ["STT", "Link báo", "Anchor", "URL đích", "Lý do"];
const remRow = r => [r.n, r.article, r.anchor, r.target, r.reason];
const toTsv = rows => rows.map(r => r.map(v => { const t = String(v ?? ""); return /[\t\r\n"]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t; }).join("\t")).join("\n");
async function copyRows(rows, what){
  try { await navigator.clipboard.writeText(toTsv(rows)); toast(`Đã sao chép ${rows.length - 1} dòng ${what}, dán thẳng vào Excel hoặc Google Sheets.`); }
  catch { toast("Trình duyệt không cho sao chép, hãy dùng nút tải Excel."); }
}
const topHead = tops => ["STT", "Mô tả trước", "Từ khóa", "Mô tả sau", "Dofollow", "URL đích", "Số link: " + tops.reduce((a, t) => a + (t.qty || 0), 0), "Ghi chú"];
const topRow = t => [t.n, t.before, t.keyword, t.after, t.dofollow, t.target, t.qty, t.note];
const urlCell = u => /^https?:/i.test(u || "") ? safeLink(u, hostOf(u) + pathOf(u), "mono") : textOrDash(u);
function partnerTools(job, res, which){
  const rows = which === "remove" ? [REM_HEAD, ...(res.meta.removals || []).map(remRow)] : [topHead(res.meta.topups || []), ...(res.meta.topups || []).map(topRow)];
  const manual = res.checks.filter(c => c.action === "KIỂM TRA LẠI").length;
  return [
    manual ? el("div", {class: "banner warn"}, el("div", {class: "grow"}, `Còn ${manual} bài chưa kiểm tra được. Nên kiểm tra lại các bài này (tab “Check textlink chi tiết”) rồi mới gửi đối tác, để danh sách đầy đủ và chính xác.`)) : null,
    el("div", {class: "toolbar"},
      el("button", {class: "btn primary", type: "button", onclick: () => downloadPartner(job, res)}, "Tải file Excel gửi đối tác (2 danh sách)"),
      el("button", {class: "btn", type: "button", onclick: () => copyRows(rows, which === "remove" ? "link báo cần xóa" : "textlink cần bù")}, "Sao chép bảng này")),
  ];
}
function tabRemove(job, res){
  const reqs = res.meta.removals || [];
  if (!reqs.length) return [...partnerTools(job, res, "remove"), el("div", {class: "card empty"}, "Không có link báo nào cần xóa.")];
  return [
    ...partnerTools(job, res, "remove"),
    el("p", {class: "hint", style: "margin:0"}, "Gồm link chưa đạt cần xóa khỏi bài và bài lỗi / không có link không được tính vào số link đã đi. Cột Lý do ghi rõ từng trường hợp."),
    el("div", {class: "table-wrap tall"}, el("table", {class: "wide"}, el("thead", null, el("tr", null, REM_HEAD.map((h, i) => el("th", {class: i === 0 ? "c" : null}, h)))),
      el("tbody", null, reqs.map(r => el("tr", {class: "row s-bad"},
        el("td", {class: "num c"}, String(r.n)), el("td", {class: "w-url"}, urlCell(r.article)),
        el("td", {class: "w-mid"}, textOrDash(r.anchor)), el("td", {class: "w-mid"}, urlCell(r.target)), el("td", {class: "w-long pre"}, textOrDash(r.reason))))))),
  ];
}
function tabTopup(job, res){
  const tops = res.meta.topups || [];
  if (!tops.length) return [...partnerTools(job, res, "topup"), el("div", {class: "card empty"}, "Không anchor nào thiếu link, không cần bù.")];
  const head = topHead(tops);
  return [
    ...partnerTools(job, res, "topup"),
    el("p", {class: "hint", style: "margin:0"}, "Cùng định dạng file kế hoạch ban đầu để đối tác triển khai gói textlink mới. Cột Ghi chú giải thích vì sao thiếu."),
    el("div", {class: "table-wrap tall"}, el("table", {class: "wide"}, el("thead", null, el("tr", null, head.map((h, i) => el("th", {class: [0, 4, 6].includes(i) ? "c" : null}, h)))),
      el("tbody", null, tops.map(t => el("tr", null,
        el("td", {class: "num c"}, String(t.n)), el("td", {class: "w-sm"}, textOrDash(t.before)), el("td", {class: "w-mid"}, el("b", null, t.keyword)),
        el("td", {class: "w-sm"}, textOrDash(t.after)), el("td", {class: "num c"}, String(t.dofollow)), el("td", {class: "w-mid"}, urlCell(t.target)),
        el("td", {class: "num c"}, el("b", null, String(t.qty))), el("td", {class: "w-long pre"}, textOrDash(t.note))))))),
  ];
}

/* ============================================================ file Excel === */
function partnerSheets(wb, job, res){
  const dom = job.targetDomain || "", day = new Date().toLocaleDateString("vi-VN");
  const rem = res.meta.removals || [], tops = res.meta.topups || [];
  const ws1 = XLSX.utils.aoa_to_sheet([["Link báo cần xóa" + (dom ? " – " + dom : "")],
    ["Ngày rà soát: " + day + " · Xóa link khỏi bài, hoặc bỏ bài khỏi danh sách nếu bài lỗi / không có link (xem cột Lý do)"], [], REM_HEAD, ...rem.map(remRow)]);
  ws1["!cols"] = [6, 52, 32, 44, 64].map(wch => ({wch}));
  if (rem.length) ws1["!autofilter"] = {ref: "A4:E" + (4 + rem.length)};
  const ws2 = XLSX.utils.aoa_to_sheet([["Textlink cần bù (triển khai gói mới)" + (dom ? " – " + dom : "")],
    ["Ngày rà soát: " + day + " · Cùng định dạng file kế hoạch"], [], topHead(tops), ...tops.map(topRow)]);
  ws2["!cols"] = [6, 18, 34, 18, 10, 50, 11, 52].map(wch => ({wch}));
  XLSX.utils.book_append_sheet(wb, ws1, "Link báo cần xóa"); XLSX.utils.book_append_sheet(wb, ws2, "Textlink cần bù");
}
function downloadPartner(job, res){
  try {
    const wb = XLSX.utils.book_new(); partnerSheets(wb, job, res);
    saveFile("gui-doi-tac-" + (slugOf(job.name) || "doi-tac") + ".xlsx", new Blob([XLSX.write(wb, {bookType: "xlsx", type: "array"})], {type: XLSX_TYPE}));
    toast("Đã lưu file gửi đối tác vào thư mục Tải xuống.");
  } catch { toast("Chưa tạo được file. Hãy thử lại."); }
}
function downloadReport(job, res){
  try {
    const sm = job.summary || {};
    const wb = XLSX.utils.book_new();
    const kpis = [["Link theo kế hoạch", sm.planTotal], ["Đối tác báo đã đi", sm.reported], ["Đạt theo kế hoạch", sm.fulfilled], ["Giữ", sm.keep], ["Xóa link", sm.remove],
      ["  trong đó bài lỗi / không có link", sm.drop], ["  trong đó xóa vì dư", sm.trim], ["Kiểm tra lại", sm.manual], ["Cần bù", sm.shortage], ["Dư", sm.surplus]];
    const ws0 = XLSX.utils.aoa_to_sheet([["Kết quả rà soát textlink báo – " + (job.targetDomain || "")],
      ["Ngày rà soát: " + fmtDate(job.finishedAt || job.createdAt) + " · Kế hoạch: " + (job.planName || "") + " · Danh sách đối tác: " + (job.deployedName || "")], [],
      ["Chỉ số", "Số link"], ...kpis, [], ["Kết luận"], ...(job.conclusions || []).map(t => ["• " + t])]);
    ws0["!cols"] = [{wch: 40}, {wch: 12}];
    XLSX.utils.book_append_sheet(wb, ws0, "Tổng quan");
    const head = LINK_COLS.filter(x => x[0] !== "pick").map(x => x[1]);
    const ws1 = XLSX.utils.aoa_to_sheet([head, ...res.checks.map(linkRowValues)]);
    ws1["!cols"] = [6, 46, 11, 10, 18, 36, 26, 40, 22, 12, 18, 14, 60, 24, 46].map(wch => ({wch}));
    ws1["!autofilter"] = {ref: "A1:O" + (res.checks.length + 1)};
    XLSX.utils.book_append_sheet(wb, ws1, "Check textlink chi tiết");
    const ws2 = XLSX.utils.aoa_to_sheet([PLAN_HEAD, ...(res.meta.planStats || []).map(planRow)]);
    ws2["!cols"] = [6, 16, 30, 16, 42, 9, 9, 9, 7, 8, 7, 34].map(wch => ({wch}));
    XLSX.utils.book_append_sheet(wb, ws2, "Đối chiếu kế hoạch");
    partnerSheets(wb, job, res);
    saveFile("textlink-" + (slugOf(job.name) || "bao-cao") + ".xlsx", new Blob([XLSX.write(wb, {bookType: "xlsx", type: "array"})], {type: XLSX_TYPE}));
    toast("Đã lưu báo cáo Excel vào thư mục Tải xuống.");
  } catch { toast("Chưa tạo được file Excel. Hãy thử lại."); }
}

/* ======================================================= xuat / nhap / xoa === */
/* Du lieu xuat duoc chuan bi san khi mo luot, de viec tai file xay ra ngay trong cu bam. */
const EXPORTS = {};
function buildExport(job){
  return Promise.all([DB.get("inputs", job.id), DB.get("results", job.id), DB.get("states", job.id)]).then(([input, results, st]) =>
    new Blob([JSON.stringify({type: "textlink-job", version: 1, exportedAt: new Date().toISOString(), app: VERSION, job, input, results, state: st ? st.state : null})], {type: "application/json"}));
}
function prepareExport(job){
  const key = job.id + "|" + (job.finishedAt || "") + "|" + (job.editedAt || "");
  if (EXPORTS[job.id] && EXPORTS[job.id].key === key) return;
  const ex = EXPORTS[job.id] = {key, blob: null};
  ex.ready = buildExport(job).then(b => (ex.blob = b)).catch(() => null);
}
async function exportJob(job){
  prepareExport(job);
  const ex = EXPORTS[job.id];
  const blob = ex.blob || await ex.ready || await buildExport(job);
  saveFile("luot-" + (slugOf(job.name) || job.id) + ".json", blob);
  toast("Đã xuất lượt kiểm tra. Gửi file này cho đồng nghiệp, họ bấm “Mở lượt kiểm tra từ file…” để xem.");
}
$("btn-import").addEventListener("click", () => { setRunsMenu(false); $("file-import").click(); });
$("file-import").addEventListener("change", async e => {
  const file = e.target.files[0]; e.target.value = ""; if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    if (!data || data.type !== "textlink-job" || !data.job || !data.results) throw new Error();
    let id = data.job.id;
    if (await DB.get("jobs", id)) id = "j" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
    const job = {...data.job, id, imported: true, status: "done"};
    delete job.progress;
    if (job.recheck && job.recheck.status === "running") job.recheck = null;
    await DB.put("jobs", job);
    if (data.input) await DB.put("inputs", {...data.input, id});
    await DB.put("results", {...data.results, id});
    if (data.state) await DB.put("states", {id, state: data.state});
    await loadJobs(); openJob(id);
    toast("Đã mở lượt kiểm tra từ file.");
  } catch { toast("File không phải lượt kiểm tra của công cụ này."); }
});
function confirmDelete(job, btn){
  if (btn.dataset.armed !== "1"){ btn.dataset.armed = "1"; btn.textContent = "Bấm lần nữa để xóa hẳn"; setTimeout(() => { if (btn.isConnected){ btn.dataset.armed = ""; btn.textContent = "Xóa lượt này"; } }, 4000); return; }
  btn.disabled = true;
  (async () => {
    for (const s of ["jobs", "inputs", "states", "results"]) await DB.del(s, job.id);
    delete S.results[job.id]; S.jobs = S.jobs.filter(j => j.id !== job.id);
    toast("Đã xóa lượt kiểm tra.");
    if (S.jobs.length) openJob(S.jobs[0].id); else openNew();
  })().catch(() => { toast("Chưa xóa được, hãy thử lại."); btn.disabled = false; });
}

/* ============================================================ khoi dong === */
async function boot(){
  $("ver").textContent = "v" + VERSION;
  go();
  try { await loadJobs(); } catch { toast("Không mở được kho dữ liệu của trình duyệt."); }
  /* luot dang chay khi dong tab -> tam dung, cho bam Tiep tuc */
  for (const j of S.jobs){
    let dirty = false;
    if (j.status === "running"){ j.status = "paused"; dirty = true; }
    if (j.recheck && j.recheck.status === "running"){ j.recheck = {status: "stopped", count: j.recheck.count}; dirty = true; }
    if (dirty) await DB.put("jobs", j);
  }
  const h = (location.hash || "").replace(/^#/, "");
  const fromHash = h.startsWith("luot-") ? S.jobs.find(j => j.id === h.slice(5)) : null;
  if (fromHash) openJob(fromHash.id);
  else if (h === "moi" || !S.jobs.length) openNew();
  else openJob(S.jobs[0].id);
}
boot();
