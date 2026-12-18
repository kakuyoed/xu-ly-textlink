/* Goi y tu khoa chu de khi nhap domain: doc trang chu, menu chuyen muc va cac URL dich trong ke hoach,
 * nhan dien nganh (bo tu soan san) roi dien 2 o: tu khoa chu de loi va tu khoa cung nganh. */
(function (G) {
"use strict";
const TL = G.TL;
const clean = TL.cleanSpace, lk = TL.looseKey;

const INDUSTRIES = [
  {id: "nang-luong", name: "năng lượng mặt trời", domains: ["techsouth.vn"],
    signals: ["dien mat troi", "nang luong mat troi", "solar", "inverter", "tam pin", "pin mat troi", "dien gio", "pin luu tru", "dien ap mai", "nang luong tai tao"],
    core: ["điện mặt trời", "điện năng lượng mặt trời", "năng lượng mặt trời", "điện áp mái", "pin mặt trời", "tấm pin", "inverter", "biến tần", "solar", "đèn năng lượng mặt trời"],
    related: ["năng lượng tái tạo", "năng lượng xanh", "năng lượng sạch", "điện gió", "điện sạch", "EVN", "hóa đơn tiền điện", "tiết kiệm điện", "net zero", "giảm phát thải",
      "tín chỉ carbon", "chuyển đổi xanh", "quy hoạch điện", "ESCO", "PPA", "lưu trữ năng lượng", "BESS", "trạm sạc"]},
  {id: "du-lich", name: "du lịch", domains: ["vietgotravels.com"],
    signals: ["du lich", "tour", "travel", "khach san", "resort", "lu hanh", "ve may bay", "homestay", "visa", "itinerary", "trip", "cruise"],
    core: ["du lịch", "tour du lịch", "tour", "lữ hành", "khách sạn", "resort", "vé máy bay", "homestay", "visa", "travel", "tour package"],
    related: ["điểm đến", "du khách", "khách du lịch", "ẩm thực", "lễ hội", "di sản", "danh lam thắng cảnh", "khu nghỉ dưỡng", "hàng không", "check-in", "kỳ nghỉ",
      "văn hóa", "ngành du lịch", "lượng khách", "destination", "tourism", "vacation", "Vietnam travel"]},
  {id: "in-an", name: "in ấn – bao bì", domains: ["intruongphu.vn"],
    signals: ["in an", "in offset", "bao bi", "hop giay", "tui giay", "tem nhan", "catalogue", "to roi", "danh thiep", "in nhanh", "in uv", "decal"],
    core: ["in ấn", "in offset", "in kỹ thuật số", "bao bì", "hộp giấy", "túi giấy", "catalogue", "tờ rơi", "danh thiếp", "tem nhãn", "decal", "in nhanh"],
    related: ["thiết kế", "nhận diện thương hiệu", "thương hiệu", "quảng cáo", "marketing", "bao bì sản phẩm", "giấy", "mực in", "máy in", "gia công", "quà tặng doanh nghiệp",
      "sự kiện", "doanh nghiệp", "sản xuất"]},
  {id: "dong-ho", name: "đồng hồ", domains: ["galle.vn"],
    signals: ["dong ho", "watch", "seiko", "citizen", "orient", "tissot", "casio", "longines", "dong ho co", "kinh sapphire"],
    core: ["đồng hồ", "đồng hồ nam", "đồng hồ nữ", "đồng hồ cơ", "đồng hồ chính hãng", "đồng hồ Thụy Sĩ", "đồng hồ Nhật", "Seiko", "Citizen", "Orient", "Tissot", "Casio"],
    related: ["phụ kiện", "thời trang", "trang sức", "quà tặng", "hàng hiệu", "xa xỉ", "chính hãng", "bộ máy", "kính sapphire", "dây da", "thương hiệu", "Thụy Sĩ", "Nhật Bản"]},
  {id: "tham-my", name: "thẩm mỹ – làm đẹp", domains: [],
    signals: ["tham my", "spa", "lam dep", "my pham", "cham soc da", "tri mun", "tri nam", "phun xam", "nang mui", "da lieu", "skincare", "tre hoa da"],
    core: ["thẩm mỹ", "làm đẹp", "spa", "chăm sóc da", "mỹ phẩm", "trị mụn", "trị nám", "da liễu", "trẻ hóa da", "phun xăm", "nâng mũi"],
    related: ["sức khỏe", "skincare", "dưỡng da", "collagen", "chống lão hóa", "phụ nữ", "bác sĩ", "phòng khám", "vẻ đẹp", "thời trang", "dinh dưỡng"]},
  {id: "y-te", name: "y tế – phòng khám", domains: [],
    signals: ["phong kham", "benh vien", "bac si", "kham benh", "dieu tri", "nha khoa", "xet nghiem", "chua benh", "trieu chung", "y khoa"],
    core: ["phòng khám", "bệnh viện", "bác sĩ", "khám bệnh", "điều trị", "nha khoa", "xét nghiệm", "chữa bệnh", "trồng răng", "niềng răng"],
    related: ["sức khỏe", "y tế", "bệnh", "triệu chứng", "thuốc", "dinh dưỡng", "bảo hiểm y tế", "vắc xin", "tiêm chủng", "phục hồi chức năng", "Bộ Y tế", "người bệnh"]},
  {id: "bat-dong-san", name: "bất động sản", domains: [],
    signals: ["bat dong san", "can ho", "chung cu", "nha dat", "dat nen", "biet thu", "nha pho", "du an", "mo ban", "shophouse"],
    core: ["bất động sản", "căn hộ", "chung cư", "nhà đất", "đất nền", "biệt thự", "nhà phố", "shophouse", "dự án"],
    related: ["xây dựng", "quy hoạch", "hạ tầng", "đô thị", "khu công nghiệp", "lãi suất", "vay mua nhà", "ngân hàng", "nội thất", "pháp lý", "sổ hồng", "cho thuê", "đầu tư"]},
  {id: "noi-that", name: "nội thất – xây dựng", domains: [],
    signals: ["noi that", "sofa", "tu bep", "ban ghe", "giuong", "thiet ke noi that", "thi cong", "vat lieu xay dung", "son nha", "gach op lat"],
    core: ["nội thất", "thiết kế nội thất", "thi công nội thất", "sofa", "bàn ghế", "tủ bếp", "giường", "vật liệu xây dựng", "sơn", "gạch"],
    related: ["kiến trúc", "nhà ở", "căn hộ", "trang trí", "decor", "gỗ", "phong thủy", "cải tạo nhà", "xây dựng", "bất động sản", "nhà phố"]},
  {id: "giao-duc", name: "giáo dục – đào tạo", domains: [],
    signals: ["khoa hoc", "du hoc", "tieng anh", "ielts", "toeic", "dao tao", "tuyen sinh", "hoc bong", "trung tam", "luyen thi"],
    core: ["khóa học", "đào tạo", "du học", "học bổng", "tiếng Anh", "IELTS", "TOEIC", "luyện thi", "tuyển sinh", "trung tâm"],
    related: ["giáo dục", "học sinh", "sinh viên", "kỳ thi", "kỹ năng", "ngoại ngữ", "đại học", "chứng chỉ", "việc làm", "phụ huynh", "Bộ Giáo dục"]},
  {id: "tai-chinh", name: "tài chính – ngân hàng", domains: [],
    signals: ["ngan hang", "the tin dung", "bao hiem", "chung khoan", "lai suat", "vay von", "tiet kiem", "co phieu", "tai chinh"],
    core: ["ngân hàng", "vay vốn", "thẻ tín dụng", "bảo hiểm", "chứng khoán", "lãi suất", "tiết kiệm", "đầu tư"],
    related: ["tài chính", "kinh tế", "doanh nghiệp", "thị trường", "cổ phiếu", "vàng", "tỷ giá", "thanh toán", "fintech", "Ngân hàng Nhà nước"]},
  {id: "cong-nghe", name: "công nghệ – thiết bị", domains: [],
    signals: ["phan mem", "dien thoai", "laptop", "may tinh", "camera", "smartphone", "cong nghe", "thiet bi", "phu kien", "ai"],
    core: ["phần mềm", "điện thoại", "laptop", "máy tính", "camera", "smartphone", "thiết bị", "công nghệ"],
    related: ["AI", "trí tuệ nhân tạo", "chuyển đổi số", "internet", "ứng dụng", "an ninh mạng", "dữ liệu", "điện tử", "viễn thông", "5G", "IoT"]},
  {id: "o-to", name: "ô tô – xe máy", domains: [],
    signals: ["o to", "oto", "xe may", "xe dien", "phu tung", "lop xe", "bao duong", "showroom", "dang kiem"],
    core: ["ô tô", "xe máy", "xe điện", "phụ tùng", "lốp xe", "bảo dưỡng", "showroom"],
    related: ["giao thông", "xăng dầu", "đăng kiểm", "trạm sạc", "lái xe", "an toàn giao thông", "thị trường ô tô", "VinFast"]},
  {id: "thuc-pham", name: "thực phẩm – ẩm thực", domains: [],
    signals: ["thuc pham", "nha hang", "do an", "mon an", "ca phe", "dac san", "thuc pham sach", "nong san", "do uong"],
    core: ["thực phẩm", "nhà hàng", "món ăn", "đồ ăn", "cà phê", "đặc sản", "thực phẩm sạch", "đồ uống"],
    related: ["ẩm thực", "nông sản", "dinh dưỡng", "sức khỏe", "an toàn thực phẩm", "giao hàng", "công thức", "nấu ăn"]},
  {id: "logistics", name: "vận chuyển – logistics", domains: [],
    signals: ["van chuyen", "chuyen phat", "logistics", "kho bai", "xuat nhap khau", "gui hang", "giao hang", "hai quan", "container"],
    core: ["vận chuyển", "chuyển phát nhanh", "logistics", "kho bãi", "xuất nhập khẩu", "gửi hàng", "giao hàng"],
    related: ["hải quan", "thương mại điện tử", "cảng", "container", "đường biển", "hàng không", "chuỗi cung ứng", "xuất khẩu"]},
];

const GENERIC = new Set(("công ty|giá|bảng giá|báo giá|giá rẻ|lắp|lắp đặt|thi công|dịch vụ|mua|bán|kinh nghiệm|chi phí|tại|uy tín|tốt nhất|tốt|top|giải pháp|loại nào|nào|là gì|rẻ|hợp lý|chuyên nghiệp|"
  + "trọn gói|hệ thống|cho|của|và|ở|từ|nhà cung cấp|đơn vị|địa chỉ|ở đâu|review|đánh giá|so sánh|hướng dẫn|cách|nên|có|không|những|các|một|mới|nhất|hiện nay|với|trong|khi|là|được|"
  + "về|tin|bài|xem|thêm|năm|tháng|ngày|này|đó|hay|hoặc|rất|cũng|đến|theo|bạn|chúng tôi|chúng|tôi|sẽ|đã|đang|vì|nếu|thì|mà|lại|ra|vào|lên|xuống|"
  + "the|and|of|for|to|in|with|on|at|by|from|best|our|your|us|we|you|a|an|is|are|or|top|new|how|what|why|all|more|"
  + "2023|2024|2025|2026|2027").split("|").map(s => s.normalize("NFC")));
const NAV_GENERIC = new Set(["trang chu", "gioi thieu", "lien he", "tin tuc", "blog", "san pham", "dich vu", "du an", "tuyen dung", "khuyen mai", "hoi dap", "chinh sach",
  "dang nhap", "dang ky", "gio hang", "tai khoan", "xem them", "video", "thu vien", "ve chung toi", "huong dan", "kien thuc", "cam nang", "tin tuc su kien", "home", "about",
  "about us", "contact", "contact us", "news", "faq", "login", "cart", "search", "tim kiem", "danh muc", "tat ca", "doi tac", "khach hang", "bao gia", "dat hang",
  "chinh sach bao mat", "dieu khoan", "thanh toan", "giao hang", "doi tra", "bao hanh", "ho tro", "hotline", "sitemap", "thong bao", "tin noi bat", "su kien", "goc tu van", "tu van",
  "linh vuc", "linh vuc hoat dong", "ho so nang luc", "chinh sach dai ly", "he thong dai ly", "dai ly", "kinh doanh", "mo ta", "cam ket", "quy trinh", "tam nhin", "su menh",
  "gia tri cot loi", "doi ngu", "co hoi nghe nghiep", "nhan cong", "chung nhan", "giai thuong", "tai lieu", "download", "tai ve", "phan phoi", "nha phan phoi",
  "chinh sach", "dieu khoan su dung", "cau hoi thuong gap", "lich su", "thanh tuu", "van hoa doanh nghiep", "thu vien anh", "hinh anh", "doi tac chien luoc"]);

const lower = s => clean(s).toLowerCase().normalize("NFC");
const words = s => clean(s).split(" ").filter(Boolean);
const uniqBy = arr => { const m = new Map(); for (const v of arr) { const k = lk(v); if (k && !m.has(k)) m.set(k, v); } return [...m.values()]; };
const overlaps = (k, list) => list.some(p => (" " + p + " ").includes(" " + k + " ") || (" " + k + " ").includes(" " + p + " "));
const MORE_GENERIC = ["chi phí", "gia đình", "chính hãng", "giải pháp", "trọn gói", "hệ thống", "công ty", "lắp đặt", "sản phẩm", "dịch vụ", "khách hàng",
  "chất lượng", "hiệu quả", "tư vấn", "miễn phí", "hỗ trợ", "liên hệ", "bảo hành", "uy tín", "giá tốt", "giá rẻ", "mới nhất", "tốt nhất", "hàng đầu", "việt nam",
  "tphcm", "hà nội", "hồ chí minh", "hcm", "toàn quốc", "báo giá", "bảng giá", "xem thêm", "chi tiết", "tin tức", "bài viết", "lợi ích", "ưu điểm", "nhược điểm", "đặc điểm",
  "sài gòn", "đà nẵng", "vũng tàu", "bà rịa", "bình dương", "đồng nai", "biên hòa", "long an", "cần thơ", "hải phòng", "nha trang", "khánh hòa", "đà lạt",
  "lâm đồng", "quảng ninh", "huế", "bình phước", "tây ninh", "tiền giang", "an giang", "cà mau", "bắc ninh", "thanh hóa", "nghệ an", "quận", "huyện", "tỉnh",
  "cấu tạo", "nguyên lý", "hoạt động", "sử dụng", "lựa chọn", "phân biệt", "kinh nghiệm", "hướng dẫn", "cách chọn", "là gì", "có nên", "bao nhiêu", "thế nào", "tại sao"];
for (const g of MORE_GENERIC) GENERIC.add(g.normalize("NFC"));

/* Moi van ban -> cac cum 1..6 tu (khoa bo dau) kem ban hien thi */
function grams(text, maxN) {
  const ws = words(text), keys = ws.map(lk), out = new Map();
  for (let n = 1; n <= (maxN || 6); n++) for (let i = 0; i + n <= ws.length; i++) {
    const ks = keys.slice(i, i + n);
    if (ks.some(k => !k)) continue;
    const key = ks.join(" ");
    if (!out.has(key)) out.set(key, ws.slice(i, i + n).join(" "));
  }
  return out;
}
/* Cat bot tu chung chung o dau / cuoi cum (vd "lắp đặt điện mặt trời giá rẻ" -> "điện mặt trời") */
function trimGeneric(text) {
  let ws = words(text);
  const isGen = arr => GENERIC.has(lower(arr.join(" ")));
  let changed = true;
  while (changed && ws.length) {
    changed = false;
    for (const n of [3, 2, 1]) {
      if (ws.length >= n && isGen(ws.slice(0, n))) { ws = ws.slice(n); changed = true; break; }
      if (ws.length >= n && isGen(ws.slice(-n))) { ws = ws.slice(0, -n); changed = true; break; }
    }
    if (ws.length && /^[\d.,%:+\-–\/&|]+$/.test(ws[0])) { ws = ws.slice(1); changed = true; }
    if (ws.length && /^[\d.,%:+\-–\/&|]+$/.test(ws[ws.length - 1])) { ws = ws.slice(0, -1); changed = true; }
  }
  return ws.join(" ");
}
/* Dem cum theo so van ban, chi giu cum "day du" (khong phai doan cat tu cum dai hon cung tan suat),
 * cat tu chung chung o hai dau, bo ten thuong hieu. Tra [{key, text, n}] */
function minePhrases(texts, brand, opt) {
  opt = opt || {};
  const counts = new Map(), display = new Map();
  for (const t of texts) for (const [k, d] of grams(t, 6)) { counts.set(k, (counts.get(k) || 0) + 1); if (!display.has(k)) display.set(k, d); }
  const minN = opt.minFreq || 2;
  const arr = [...counts.entries()].filter(([, n]) => n >= minN);
  const byLen = arr.sort((a, b) => b[0].length - a[0].length);
  const kept = [];
  for (const [k, n] of byLen) {
    /* bo cum con khi cum dai hon chua no gan nhu luc nao cung di kem (>= 75% so lan) */
    if (byLen.some(([k2, n2]) => k2 !== k && n2 >= n * 0.75 && (" " + k2 + " ").includes(" " + k + " "))) continue;
    kept.push([k, n]);
  }
  const out = new Map();
  for (const [k, n] of kept) {
    const text = trimGeneric(display.get(k)), key = lk(text), nw = key ? key.split(" ").length : 0;
    if (!key || GENERIC.has(lower(text))) continue;
    if (nw < 2 || nw > 5) continue;
    if (brand && key.replace(/\s/g, "").includes(brand)) continue;
    const prev = out.get(key);
    if (!prev || prev.n < n) out.set(key, {key, text: lower(text), n});
  }
  return [...out.values()].sort((a, b) => b.n - a.n || b.key.length - a.key.length);
}

function fromPlan(domain, planRows, brand) {
  const rows = (planRows || []).filter(r => !domain || TL.registrableDomain(r.target_url) === TL.registrableDomain(domain));
  return {phrases: minePhrases(rows.map(r => r.keyword), brand), text: rows.map(r => r.keyword).join(" . ")};
}

/* Doc 1 trang: tieu de, mo ta, heading, nhan menu/chuyen muc, breadcrumb */
function readSite(html, url) {
  const doc = TL.parseHtml(html);
  doc.querySelectorAll("script, style, noscript, template, svg").forEach(x => x.remove());
  const meta = n => { const m = doc.querySelector(`meta[name="${n}" i], meta[property="${n}" i]`); return m ? clean(m.getAttribute("content")) : ""; };
  const heads = [...doc.querySelectorAll("h1, h2, h3")].map(h => TL.textOf(h)).filter(t => t && t.length <= 120).slice(0, 80);
  const navSel = "header a, nav a, [class*=menu] a, [id*=menu] a, [class*=nav] a, [class*=category] a, [class*=danh-muc] a, .breadcrumb a, [class*=breadcrumb] a";
  let nav = [];
  try { nav = [...doc.querySelectorAll(navSel)].map(a => TL.textOf(a)).filter(t => t && t.length >= 3 && t.length <= 60); } catch {}
  return {url, title: clean((doc.querySelector("title") || {}).textContent || ""), desc: meta("description") || meta("og:description"),
    keywords: meta("keywords"), heads, nav: nav.slice(0, 200)};
}

function detectIndustry(domain, hay) {
  const byDomain = INDUSTRIES.find(x => x.domains.includes(domain));
  if (byDomain) return byDomain;
  let best = null, bestS = 0;
  for (const ind of INDUSTRIES) {
    let s = 0;
    for (const sg of ind.signals) { let i = hay.indexOf(" " + sg + " "); while (i >= 0) { s++; i = hay.indexOf(" " + sg + " ", i + sg.length + 1); } }
    if (s > bestS) { best = ind; bestS = s; }
  }
  return bestS >= 4 ? best : null;
}

/* fetchText(url) -> {status, content}. Tra ve {core, related, industry, note, pages}. */
async function suggest({domain, planRows, fetchText}) {
  domain = TL.registrableDomain(domain || "");
  const brand = lk((domain || "").split(".")[0]).replace(/\s/g, "");
  const plan = fromPlan(domain, planRows, brand);
  const pages = [];
  if (domain && fetchText) {
    const urls = ["https://" + domain + "/"];
    const cnt = new Map();
    for (const r of planRows || []) if (TL.registrableDomain(r.target_url) === domain) cnt.set(r.target_url, (cnt.get(r.target_url) || 0) + 1);
    urls.push(...[...cnt.entries()].sort((a, b) => b[1] - a[1]).slice(0, 5).map(x => x[0]));
    const got = await Promise.all(urls.map(async u => { try { const r = await fetchText(u); return r && r.status === 200 && r.content ? readSite(r.content, u) : null; } catch { return null; } }));
    pages.push(...got.filter(Boolean));
  }
  /* cum tu tren site: nhan menu / chuyen muc (ngan, 2-5 tu hoac 1 tu dac thu) + cum lap lai o tieu de, heading */
  const navPhrases = [], seenNav = new Set();
  for (const pg of pages) for (const label of pg.nav) {
    const text = trimGeneric(label), k = lk(text), n = k ? k.split(" ").length : 0;
    if (!k || seenNav.has(k) || NAV_GENERIC.has(k) || NAV_GENERIC.has(lk(label)) || GENERIC.has(lower(text)) || /^\d/.test(k)) continue;
    if (brand && k.replace(/\s/g, "").includes(brand)) continue;
    seenNav.add(k);
    if ((n >= 2 && n <= 5) || (n === 1 && k.length >= 4)) navPhrases.push({key: k, text: n === 1 ? text : lower(text), n: 3});
  }
  const docs = pages.flatMap(pg => [pg.title, pg.desc, ...pg.keywords.split(","), ...pg.heads]).filter(Boolean);
  const site = [];
  for (const x of [...navPhrases, ...minePhrases(docs, brand)]) if (!site.some(y => y.key === x.key)) site.push(x);

  const hay = " " + lk([plan.text, ...docs, ...pages.flatMap(p => p.nav)].join(" . ")) + " ";
  const ind = detectIndustry(domain, hay);
  const planWords = new Set(plan.phrases.flatMap(p => p.key.split(" ")).concat(lk(plan.text).split(" ").filter(w => w.length >= 3)));
  const shares = k => k.split(" ").filter(w => w.length >= 2 && planWords.has(w)).length >= Math.min(2, k.split(" ").length);

  let core = [], related = [];
  if (ind) {
    const pre = ind.core.map(lk);
    core = [...ind.core, ...plan.phrases.filter(p => !overlaps(p.key, pre)).slice(0, 10).map(p => p.text)];
    const coreK = uniqBy(core).map(lk);
    /* cum lay them tu website chi giu khi chua tron mot thuat ngu cua nganh (vd "pin lưu trữ lithium"),
     * de tranh nhan menu kieu "phân phối", "đầu tư", "hồ sơ năng lực" */
    const terms = [...ind.core, ...ind.related, ...ind.signals].map(lk).filter(t => t.includes(" ") || t.length >= 5);
    const inIndustry = s => {
      if (/[,;:!?]/.test(s.text)) return false;
      const n = s.key.split(" ").length;
      return terms.some(t => n <= t.split(" ").length + 2 && (" " + s.key + " ").includes(" " + t + " "));
    };
    related = [...ind.related, ...site.filter(s => inIndustry(s) && !overlaps(s.key, coreK) && !overlaps(s.key, ind.related.map(lk))).slice(0, 8).map(s => s.text)];
  } else {
    core = [...plan.phrases.slice(0, 10).map(p => p.text), ...site.filter(s => shares(s.key)).slice(0, 8).map(s => s.text)];
    const coreK = uniqBy(core).map(lk);
    related = site.filter(s => !overlaps(s.key, coreK)).slice(0, 16).map(s => s.text);
  }
  core = uniqBy(core);
  const coreK = core.map(lk);
  related = uniqBy(related).filter(r => !coreK.includes(lk(r)));
  let note;
  if (!domain) note = "Nhập domain để tự điền từ khóa.";
  else if (!core.length && !related.length) note = `Chưa đủ dữ liệu để gợi ý cho ${domain}: hãy dán kế hoạch hoặc tự nhập từ khóa.`;
  else note = `Đã đọc ${pages.length} trang của ${domain}` + (ind ? ` (nhận diện ngành: ${ind.name})` : " (chưa có bộ từ soạn sẵn cho ngành này, gợi ý lấy từ nội dung website)")
    + (plan.phrases.length ? " và các từ khóa trong kế hoạch" : "") + ". Xem lại, thấy sai thì sửa trước khi chạy.";
  return {core, related, industry: ind ? ind.name : "", note, pages: pages.length};
}

G.TLSuggest = {suggest, INDUSTRIES};
})(typeof window !== "undefined" ? window : globalThis);
