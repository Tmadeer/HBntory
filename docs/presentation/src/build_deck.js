// Builds docs/presentation/HBntory.pptx (Task 8).
//   cd docs/presentation/src; npm install; node build_deck.js
// The .pptx is the deliverable: small text edits can be made directly in PowerPoint.
// Theme: a warehouse. Slide titles are shipping labels, slide numbers are tracking codes
// (HB-SLIDE-nn), the architecture is a warehouse floor map, icons are drawn with shapes.

const path = require("path");
const pptxgen = require("pptxgenjs");

const OUT = path.resolve(__dirname, "..", "HBntory.pptx");
const SHOTS = path.resolve(__dirname, "..", "..", "screenshots");

const THEME = {
  name: "HBntory Warehouse",
  headFontFace: "Arial",
  bodyFontFace: "Arial",
  colors: {
    dk1: "1F2328", lt1: "FFFFFF", dk2: "1B2838", lt2: "EEF0F3",
    accent1: "E8811A", accent2: "FFC20E", accent3: "C9A26B", accent4: "5B6B7C",
    accent5: "2E8B57", accent6: "C0392B", hlink: "1B6FB5", folHlink: "6B4FA0",
  },
};
// Extra warehouse tones (hex): cardboard, tape, wood.
const H = {
  kraft: "D2AE78", kraftLight: "F4E7CF", kraftDark: "8C6A3F", tape: "E9D3A6",
  wood: "B9874F", woodDark: "7A5530", steelLight: "C9D1DA", navyLight: "2C3E55", ink: "1F2328",
};

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "HBntory: Project Presentation";
pres.author = "Tumadhir Hani Fatta, Shada Abdulaziz Haddad, Sarah Ali Alshahrani";
const C = pres.SchemeColor;
const S = pres.shapes;

// ---------------------------------------------------------------- helpers
const BARS = [2, 1, 1, 3, 1, 2, 1, 1, 2, 3, 1, 1, 2, 1, 3, 1, 1, 2, 1, 2, 2, 1, 1, 3, 1, 1, 2, 1, 1, 2, 3, 1];

function barcodeRects(x, y, w, h, color) {
  const total = BARS.reduce((a, b) => a + b, 0);
  const unit = w / total;
  const out = [];
  let cx = x;
  BARS.forEach((b, i) => {
    if (i % 2 === 0) out.push({ x: cx, y, w: b * unit, h, color });
    cx += b * unit;
  });
  return out;
}

function barcode(slide, x, y, w, h, color = H.ink) {
  barcodeRects(x, y, w, h, color).forEach((r, i) =>
    slide.addShape(S.RECTANGLE, { x: r.x, y: r.y, w: r.w, h: r.h, fill: { color: r.color }, line: { type: "none" }, objectName: `barcode-${i}` }));
}

// PowerPoint reorders Latin letters and digits inside a run marked as Arabic ("qwen3:8b" shows
// as "b3:8qwen", spaces next to English disappear). So every Arabic string is split into runs:
// each Latin/digit sequence gets its own en-US run, the rest stays an ar-SA run.
const WORD = "[A-Za-z0-9*][A-Za-z0-9_:.\\-\\/=*>@#&']*";
const LATIN_RE = new RegExp(`${WORD}(?:(?:[ ]+|[ ]*[+·][ ]*)${WORD})*`, "g");

function bidiRuns(text, opts) {
  const runs = [];
  let last = 0;
  for (const m of text.matchAll(LATIN_RE)) {
    let t = m[0];
    while (/[.,:;]$/.test(t)) t = t.slice(0, -1);
    if (!t) continue;
    if (m.index > last) runs.push({ text: text.slice(last, m.index), options: { ...opts, lang: "ar-SA" } });
    runs.push({ text: t, options: { ...opts, lang: "en-US" } });
    last = m.index + t.length;
  }
  if (last < text.length) runs.push({ text: text.slice(last), options: { ...opts, lang: "ar-SA" } });
  return runs;
}

// String or [{ text, options }] -> runs for one right-to-left text box.
function arRuns(content, opts = {}) {
  let items = typeof content === "string" ? [{ text: content, options: {} }] : content;
  // A "\n" is a line break chosen by hand, so that every line starts with an Arabic word.
  items = items.flatMap((item) => {
    const parts = String(item.text).split("\n");
    return parts.map((text, i) => ({ text, options: { ...(item.options || {}), ...(i < parts.length - 1 ? { breakLine: true } : {}) } }));
  });
  const out = [];
  items.forEach((item) => {
    const o = { ...opts, ...(item.options || {}), rtlMode: true };
    const brk = o.breakLine;
    delete o.breakLine;
    const runs = bidiRuns(item.text, o);
    if (brk && runs.length) runs[runs.length - 1].options.breakLine = true;
    out.push(...runs);
  });
  return out;
}

// Arabic text: right-to-left paragraph, right aligned.
function ar(slide, text, o = {}) {
  slide.addText(arRuns(text), { isTextBox: true, rtlMode: true, align: "right", lang: "ar-SA", valign: "top", margin: 0.04, color: C.text1, fontSize: 16, ...o });
}
// English / code text.
function en(slide, text, o = {}) {
  slide.addText(text, { isTextBox: true, align: "left", lang: "en-US", valign: "middle", margin: 0, color: C.text1, fontSize: 14, ...o });
}

function rect(slide, x, y, w, h, fill, line, extra = {}) {
  slide.addShape(S.RECTANGLE, { x, y, w, h, fill: { color: fill }, line: line || { type: "none" }, ...extra });
}

function slideRect(slide, x, y, w, h, fill) {
  slide.addShape(S.RECTANGLE, { x, y, w, h, fill: { color: fill }, line: { type: "none" } });
}

function shadow() {
  return { type: "outer", color: "000000", opacity: 0.18, blur: 4, offset: 2, angle: 90 };
}

// A cardboard box seen from the front, with packing tape and a flap line.
function box(slide, x, y, w, h, opts = {}) {
  rect(slide, x, y, w, h, H.kraft, { color: H.kraftDark, width: 1 }, { objectName: opts.name || "box" });
  rect(slide, x + w * 0.42, y, w * 0.16, h, H.tape);
  slide.addShape(S.LINE, { x, y: y + h * 0.24, w, h: 0, line: { color: H.kraftDark, width: 0.75 } });
  if (opts.label) {
    const lw = w * 0.34, lh = h * 0.3;
    rect(slide, x + w * 0.06, y + h * 0.55, lw, lh, "FFFFFF", { color: H.kraftDark, width: 0.5 });
    barcode(slide, x + w * 0.08, y + h * 0.6, lw * 0.85, lh * 0.55);
  }
  if (opts.hazard) hazardTape(slide, x, y + h * 0.4, w, h * 0.16);
}

// Yellow and black warning tape.
function hazardTape(slide, x, y, w, h) {
  rect(slide, x, y, w, h, C.accent2);
  const step = h * 1.6;
  for (let cx = x + step * 0.2; cx + step * 0.5 < x + w; cx += step) {
    slide.addShape(S.PARALLELOGRAM, { x: cx, y, w: step * 0.75, h, fill: { color: H.ink }, line: { type: "none" } });
  }
}

function pallet(slide, x, y, w) {
  const board = 0.07, block = 0.13, bw = 0.42;
  rect(slide, x, y, w, board, H.wood, { color: H.woodDark, width: 0.5 });
  [0, 0.5, 1].forEach((f) => rect(slide, x + f * (w - bw), y + board, bw, block, H.wood, { color: H.woodDark, width: 0.5 }));
  rect(slide, x, y + board + block, w, board, H.wood, { color: H.woodDark, width: 0.5 });
}

// Orange "dock door" badge with a port number.
function portBadge(slide, x, y, text) {
  slide.addShape(S.RECTANGLE, { x, y, w: 0.82, h: 0.3, fill: { color: C.accent1 }, line: { type: "none" } });
  en(slide, text, { x, y, w: 0.82, h: 0.3, fontSize: 11, bold: true, color: C.background1, align: "center" });
}

function line(slide, x, y, w, h, o = {}) {
  const ln = { color: o.color || C.text2, width: o.width || 1.75, ...(o.dash ? { dashType: "dash" } : {}), ...(o.arrow ? { endArrowType: "triangle" } : {}) };
  slide.addShape(S.LINE, { x, y, w, h, line: ln, flipH: !!o.flipH, flipV: !!o.flipV });
}

// ---------------------------------------------------------------- layouts
// A shipping label across the top: barcode + tracking code on the left, title on the right.
function labelObjects(onDark) {
  const objs = [
    { rect: { x: 0.55, y: 0.32, w: 12.23, h: 1.05, fill: { color: C.background1 }, line: { color: onDark ? C.accent1 : C.text2, width: 1.5 } } },
    { line: { x: 2.98, y: 0.44, w: 0, h: 0.81, line: { color: C.accent4, width: 1, dashType: "dash" } } },
  ];
  barcodeRects(0.75, 0.43, 2.05, 0.5, H.ink).forEach((r) =>
    objs.push({ rect: { x: r.x, y: r.y, w: r.w, h: r.h, fill: { color: r.color } } }));
  objs.push({ placeholder: { options: { name: "track", type: "body", x: 0.72, y: 0.96, w: 2.11, h: 0.32, fontFace: "Courier New", fontSize: 12, bold: true, color: C.text2, align: "center", valign: "middle", margin: 0 }, text: "" } });
  objs.push({ placeholder: { options: { name: "title", type: "title", x: 3.15, y: 0.37, w: 9.45, h: 0.95, fontSize: 30, bold: true, color: C.text2, align: "right", valign: "middle", margin: 0.05 }, text: "" } });
  objs.push({ text: { text: "HBntory · Holberton", options: { x: 0.55, y: 7.08, w: 3.5, h: 0.3, fontSize: 10, color: onDark ? H.steelLight : C.accent4, margin: 0 } } });
  return objs;
}

pres.defineSlideMaster({ title: "WH_COVER", background: { color: C.text2 }, objects: [] });
pres.defineSlideMaster({ title: "WH_LIGHT", background: { color: C.background2 }, objects: labelObjects(false) });
pres.defineSlideMaster({ title: "WH_DARK", background: { color: C.text2 }, objects: labelObjects(true) });

function contentSlide(section, master, title, n) {
  const slide = pres.addSlide({ masterName: master, sectionTitle: section });
  slide.addText(arRuns(title), { placeholder: "title", rtlMode: true, align: "right", lang: "ar-SA" });
  slide.addText(`HB-SLIDE-${String(n).padStart(2, "0")}`, { placeholder: "track", align: "center" });
  return slide;
}

const SEC_A = "الجزء الأول: المقدمة والمعمارية (A)";
const SEC_B = "الجزء الثاني: الأجزاء والبيانات والصلاحيات (B)";
const SEC_C = "الجزء الثالث: الذكاء الاصطناعي والقرارات والاختبارات (C)";

// ================================================================ 1. Cover
pres.addSection({ title: SEC_A });
{
  const s = pres.addSlide({ masterName: "WH_COVER", sectionTitle: SEC_A });
  // Stack of boxes on a pallet.
  pallet(s, 0.95, 6.28, 4.5);
  [1.0, 2.52, 4.04].forEach((x, i) => box(s, x, 5.08, 1.42, 1.18, { label: i === 0, name: `box-bottom-${i}` }));
  box(s, 1.76, 3.86, 1.42, 1.18, { hazard: true, name: "box-middle-0" });
  box(s, 3.28, 3.86, 1.42, 1.18, { name: "box-middle-1" });
  box(s, 2.52, 2.64, 1.42, 1.18, { label: true, name: "box-top" });

  en(s, "HBntory", { x: 5.9, y: 1.0, w: 6.88, h: 1.1, fontSize: 60, bold: true, color: C.background1, align: "right" });
  ar(s, "نظام إدارة مخزون لشركة تجزئة متعددة الفروع", { x: 5.9, y: 2.15, w: 6.88, h: 0.6, fontSize: 24, color: H.kraftLight });
  ar(s, "عرض مشروع مدرسة هولبرتون (Holberton)", { x: 5.9, y: 2.8, w: 6.88, h: 0.45, fontSize: 16, color: H.steelLight });

  const team = [["A", "Tumadhir Hani Fatta"], ["B", "Shada Abdulaziz Haddad"], ["C", "Sarah Ali Alshahrani"]];
  team.forEach(([letter, name], i) => {
    const y = 3.75 + i * 0.82;
    rect(s, 7.98, y, 4.8, 0.64, C.background1, null, { shadow: shadow(), objectName: `team-tag-${letter}` });
    s.addShape(S.OVAL, { x: 8.12, y: y + 0.24, w: 0.16, h: 0.16, fill: { color: C.text2 }, line: { type: "none" } });
    rect(s, 12.14, y, 0.64, 0.64, C.accent1);
    en(s, letter, { x: 12.14, y, w: 0.64, h: 0.64, fontSize: 20, bold: true, color: C.background1, align: "center" });
    en(s, name, { x: 8.45, y, w: 3.55, h: 0.64, fontSize: 18, bold: true, color: C.text2, align: "right" });
  });

  barcode(s, 0.95, 6.82, 1.5, 0.3, H.steelLight);
  en(s, "HB-SLIDE-01", { x: 2.6, y: 6.8, w: 2.0, h: 0.34, fontFace: "Courier New", fontSize: 12, bold: true, color: H.steelLight });
  s.addNotes("المتحدث A. نرحّب، ونعرّف الفريق: A وB وC. HBntory نظام مخزون لشركة تجزئة لها عدة فروع. كل واحد منا بيعرض جزء، وبنسوي ديمو مباشر.");
}

// ================================================================ 2. Problem
{
  const s = contentSlide(SEC_A, "WH_LIGHT", "المشكلة، ووش يسوي النظام (HBntory)", 2);
  // Screenshots, framed like photos pinned to a box.
  s.addImage({ path: path.join(SHOTS, "bo-04-stock-added.jpg"), x: 0.62, y: 1.68, w: 3.85, h: 4.37, shadow: shadow(), objectName: "shot-backoffice" });
  s.addImage({ path: path.join(SHOTS, "e2e-stock-added-then-ai-answer.jpg"), x: 3.22, y: 2.45, w: 3.3, h: 4.25, shadow: shadow(), objectName: "shot-client" });
  rect(s, 0.62, 6.12, 1.6, 0.36, H.kraft, { color: H.kraftDark, width: 0.75 });
  en(s, "Backoffice", { x: 0.62, y: 6.12, w: 1.6, h: 0.36, fontSize: 12, bold: true, align: "center" });
  rect(s, 4.92, 6.76, 1.6, 0.36, H.kraft, { color: H.kraftDark, width: 0.75 });
  ar(s, "صفحة العميل", { x: 4.92, y: 6.76, w: 1.6, h: 0.36, fontSize: 12, bold: true, align: "center", valign: "middle" });

  rect(s, 6.9, 1.68, 5.88, 1.42, C.background1, { color: C.accent1, width: 1.25 }, { objectName: "problem-card" });
  ar(s, [
    { text: "المشكلة", options: { bold: true, color: C.accent1, fontSize: 15, breakLine: true } },
    { text: "المخزون موزّع على عدة فروع. الموظف يبي يدير مخزون فرعه بأمان، والعميل يبي يعرف وين يلقى المنتج.", options: { fontSize: 17 } },
  ], { x: 7.05, y: 1.76, w: 5.58, h: 1.28, valign: "middle" });

  const rows = [
    ["لوحة الموظفين (Backoffice)", "الموظف يدير مخزون فرعه فقط، والأدمن يدير المستخدمين فقط"],
    ["صفحة العميل", "يسأل بالعربي أو الإنجليزي، بدون تسجيل دخول"],
    ["مساعد ذكي (AI agent)", "يجاوب من بيانات المتجر فقط، وإذا ما لقى المعلومة يقول"],
  ];
  rows.forEach(([head, body], i) => {
    const y = 3.4 + i * 1.18;
    rect(s, 6.9, y, 5.88, 1.02, C.background1, null, { shadow: shadow(), objectName: `solution-${i}` });
    box(s, 11.92, y + 0.17, 0.7, 0.68, { name: `solution-icon-${i}` });
    ar(s, [
      { text: head, options: { bold: true, fontSize: 17, color: C.text2, breakLine: true } },
      { text: body, options: { fontSize: 15 } },
    ], { x: 7.05, y: y + 0.08, w: 4.72, h: 0.88 });
  });
  s.addNotes("المتحدث A. شركة تجزئة لها فروع. الموظف يحتاج يدير مخزون فرعه، والعميل يحتاج يعرف وين المنتج. سوّينا جزأين: Backoffice للموظفين، وصفحة للعميل يجاوبه فيها AI agent من بيانات المتجر فقط. اللقطتين: إضافة مخزون من الـBackoffice، وبعدها رد العميل يعكس الكمية.");
}

// ================================================================ 3. Architecture map
{
  const s = contentSlide(SEC_A, "WH_LIGHT", "المعمارية: خريطة المستودع ومسارات الشحن", 3);
  // People outside the warehouse.
  rect(s, 0.55, 1.95, 1.6, 0.95, C.text2, null, { objectName: "staff" });
  en(s, "Staff\nbrowser", { x: 0.55, y: 1.95, w: 1.6, h: 0.95, fontSize: 13, bold: true, color: C.background1, align: "center" });
  rect(s, 0.55, 3.3, 1.6, 2.3, C.text2, null, { objectName: "customer" });
  en(s, "Customer\nbrowser", { x: 0.55, y: 3.3, w: 1.6, h: 2.3, fontSize: 13, bold: true, color: C.background1, align: "center" });

  // Warehouse floor = docker compose.
  rect(s, 2.4, 1.58, 8.35, 4.8, C.background1, { color: C.accent4, width: 1.25, dashType: "dash" }, { objectName: "compose-floor" });
  en(s, "docker compose · project hbntory", { x: 2.55, y: 6.04, w: 3.4, h: 0.28, fontSize: 11, color: C.accent4, italic: true });

  // Docker networks (ADR-017): a small tag above each station, like the port badge.
  const NET = { backend: C.text2, ai: THEME.colors.folHlink, web: C.accent4 };
  const TAG_W = { backend: 0.76, ai: 0.4, web: 0.5 };
  const netTag = (x, y, net) => {
    slideRect(s, x, y, TAG_W[net], 0.26, NET[net]);
    en(s, net, { x, y, w: TAG_W[net], h: 0.26, fontSize: 10, bold: true, color: C.background1, align: "center" });
    return TAG_W[net];
  };
  const station = (x, y, w, name, tech, port, store, nets = []) => {
    rect(s, x, y, w, 0.95, store ? H.kraftLight : C.background1, { color: store ? H.kraftDark : C.text2, width: 1.25 }, { objectName: `station-${name}` });
    en(s, name, { x, y: y + 0.14, w, h: 0.34, fontSize: 13, bold: true, align: "center", color: C.text2 });
    en(s, tech, { x, y: y + 0.5, w, h: 0.3, fontSize: 11, align: "center", color: C.accent4 });
    if (port) portBadge(s, x + w - 0.88, y - 0.16, port);
    let tx = x + 0.06;
    nets.forEach((net) => { tx += netTag(tx, y - 0.13, net) + 0.04; });
  };
  station(2.65, 1.95, 2.2, "backoffice", "Flask SSR + gunicorn", ":8000", false, ["backend"]);
  station(2.65, 3.3, 2.2, "client_web", "nginx static", ":8080", false, ["web"]);
  station(2.65, 4.65, 2.2, "ai_service", "FastAPI + agent", ":8001", false, ["ai"]);
  station(5.5, 4.65, 2.2, "product_mcp_server", "MCP · Streamable HTTP", ":8002", false, ["backend", "ai"]);
  station(8.35, 1.95, 1.95, "products-api", "external · read-only", ":5001", true, ["backend"]);
  station(8.35, 3.3, 1.95, "db", "PostgreSQL 16 · internal", null, true, ["backend"]);
  // The model, outside Docker: Groq in the cloud (primary), Ollama on the host (backup).
  rect(s, 10.95, 4.1, 1.83, 1.5, C.background1, { color: C.accent4, width: 1.25, dashType: "dash" }, { objectName: "station-llm" });
  en(s, "Groq (cloud)", { x: 10.95, y: 4.18, w: 1.83, h: 0.3, fontSize: 13, bold: true, align: "center", color: C.text2 });
  en(s, "primary · qwen3.8-27b", { x: 10.95, y: 4.46, w: 1.83, h: 0.26, fontSize: 10, align: "center", color: C.accent1, bold: true });
  slideRect(s, 11.15, 4.82, 1.43, 0.015, C.accent4);
  en(s, "Ollama (host)", { x: 10.95, y: 4.9, w: 1.83, h: 0.3, fontSize: 12, bold: true, align: "center", color: C.text2 });
  en(s, "backup · qwen3:8b", { x: 10.95, y: 5.18, w: 1.83, h: 0.26, fontSize: 10, align: "center", color: C.accent4 });

  const cap = (text, x, y, w, align = "center") => en(s, text, { x, y, w, h: 0.26, fontSize: 11, color: C.text2, align, italic: true });
  // Paths. Solid = read/write, dashed = read-only.
  line(s, 2.15, 2.425, 0.5, 0, { arrow: true });
  line(s, 2.15, 3.775, 0.5, 0, { arrow: true });
  line(s, 2.15, 5.125, 0.5, 0, { arrow: true });
  line(s, 4.85, 2.425, 3.5, 0, { arrow: true }); cap("REST JSON", 5.5, 2.12, 2.2);
  line(s, 4.85, 2.72, 1.0, 0); line(s, 5.85, 2.72, 0, 0.83); line(s, 5.85, 3.55, 2.5, 0, { arrow: true }); cap("SQL read/write", 6.0, 3.25, 2.2);
  line(s, 4.85, 5.125, 0.65, 0, { arrow: true }); cap("MCP", 4.85, 4.83, 0.65);
  line(s, 6.2, 4.0, 0, 0.52, { dash: true }); /* ends at the top of the MCP "backend" tag */ line(s, 6.2, 4.0, 2.15, 0, { dash: true, arrow: true }); cap("SELECT only", 6.3, 4.05, 1.5, "left");
  line(s, 7.7, 5.125, 2.85, 0, { dash: true }); line(s, 10.55, 2.425, 0, 2.7, { dash: true }); line(s, 10.3, 2.425, 0.25, 0, { dash: true, arrow: true, flipH: true }); cap("REST", 9.45, 5.15, 1.0);
  line(s, 3.75, 5.6, 0, 0.35); line(s, 3.75, 5.95, 8.11, 0); line(s, 11.86, 5.6, 0, 0.35, { arrow: true, flipV: true }); cap("HTTP: chat + tools", 6.4, 6.0, 2.6);

  // Legend.
  line(s, 10.6, 6.7, 0.7, 0); ar(s, "قراءة وكتابة", { x: 11.35, y: 6.55, w: 1.43, h: 0.32, fontSize: 13, valign: "middle" });
  line(s, 7.55, 6.7, 0.7, 0, { dash: true }); ar(s, "قراءة فقط", { x: 8.3, y: 6.55, w: 1.4, h: 0.32, fontSize: 13, valign: "middle" });
  portBadge(s, 3.9, 6.56, ":8000"); ar(s, "المنفذ على جهازك", { x: 4.78, y: 6.55, w: 2.3, h: 0.32, fontSize: 13, valign: "middle" });
  // Second legend row: the networks. product_mcp_server carries both tags: the only bridge.
  ar(s, "الشبكات:", { x: 11.93, y: 6.94, w: 0.85, h: 0.3, fontSize: 12, bold: true, valign: "middle" });
  [["backend", "الخلفية (backend_net)", 11.85, 1.7], ["ai", "الذكاء الاصطناعي (ai_net)", 9.22, 2.0], ["web", "الصفحة (web_net)", 6.29, 1.35]]
    .forEach(([net, label, right, w]) => {
      const tw = TAG_W[net];
      netTag(right - tw, 6.96, net);
      ar(s, label, { x: right - tw - 0.08 - w, y: 6.94, w, h: 0.3, fontSize: 11, valign: "middle" });
    });
  s.addNotes("المتحدث A. ست خدمات في Docker بأمر واحد، وOllama على الجهاز. الخدمات في شبكتين منفصلتين: الذكاء الاصطناعي في شبكته، وقاعدة البيانات في شبكة الخلفية، وخادم الأدوات هو الجسر الوحيد بينهم، فالذكاء الاصطناعي ما عنده أي طريق لقاعدة البيانات. الموظف يكلّم الـbackoffice على 8000، وهو يكتب في PostgreSQL ويقرأ أسماء المنتجات من الـAPI. العميل يفتح الصفحة على 8080، والمتصفح يرسل السؤال للـai_service على 8001. الـagent يستدعي أدوات الـMCP على 8002، والـMCP يقرأ فقط من الـAPI ومن القاعدة بحساب القراءة فقط. الخط المتقطع يعني قراءة فقط.");
}

// ================================================================ 4. Roles
pres.addSection({ title: SEC_B });
{
  const s = contentSlide(SEC_B, "WH_LIGHT", "دور كل جزء في سطر", 4);
  const items = [
    ["backoffice", ":8000", "موقع الموظفين: الدخول، والمخزون، وإدارة المستخدمين"],
    ["db", ":5432", "قاعدة البيانات (PostgreSQL) فيها الفروع والمستخدمين والمخزون برمز المنتج (SKU) فقط"],
    ["external-products-api", ":5001", "كتالوج المنتجات الجاهز للقراءة فقط، وعدد منتجاته (40)"],
    ["product_mcp_server", ":8002", "ثماني أدوات للمنتجات والمخزون وكلها قراءة فقط (MCP)"],
    ["ai_service", ":8001", "المساعد الذكي (AI agent) يفهم السؤال ويستدعي الأدوات ويكتب الرد"],
    ["client_web", ":8080", "صفحة العميل: سؤال وجواب بدون تسجيل دخول"],
    ["Groq / Ollama", "", "النموذج السحابي (Groq) أو المحلي (qwen3:8b) بالتبديل"],
  ];
  items.forEach(([name, port, desc], i) => {
    const col = i < 4 ? 0 : 1, row = i % 4;
    const x = col === 0 ? 6.83 : 0.55, y = 1.68 + row * 1.3;
    rect(s, x, y, 5.95, 1.12, C.background1, null, { shadow: shadow(), objectName: `role-${name}` });
    box(s, x + 5.0, y + 0.2, 0.78, 0.72, { name: `role-icon-${name}` });
    if (port) portBadge(s, x + 0.15, y + 0.12, port);
    en(s, name, { x: x + 1.1, y: y + 0.08, w: 3.75, h: 0.38, fontSize: 17, bold: true, color: C.text2, align: "right" });
    ar(s, desc, { x: x + 0.15, y: y + 0.5, w: 4.7, h: 0.55, fontSize: 15 });
  });
  // The eighth slot: the single command.
  rect(s, 0.55, 5.58, 5.95, 1.12, C.text2, null, { objectName: "one-command" });
  ar(s, "أمر واحد يشغّل الخدمات الست:", { x: 0.7, y: 5.66, w: 5.65, h: 0.42, fontSize: 15, color: H.kraftLight });
  en(s, "docker compose up -d", { x: 0.7, y: 6.1, w: 5.65, h: 0.45, fontFace: "Courier New", fontSize: 18, bold: true, color: C.accent2, align: "center" });
  s.addNotes("المتحدث B. نمر على كل صندوق بسطر واحد. الـbackoffice للموظفين، والقاعدة تحفظ الفروع والمستخدمين والمخزون، والـAPI جاهز للقراءة فقط، والـMCP فيه 8 أدوات، والـai_service هو الـagent، وclient_web صفحة العميل، وOllama النموذج على الجهاز. وكلها تشتغل بأمر واحد.");
}

// ================================================================ 5. Data
{
  const s = contentSlide(SEC_B, "WH_LIGHT", "البيانات: وش ينحفظ عندنا، ووش يجي من واجهة المنتجات (API)", 5);
  ar(s, "عندنا في قاعدة البيانات (PostgreSQL)", { x: 6.9, y: 1.58, w: 5.88, h: 0.45, fontSize: 20, bold: true, color: C.text2 });
  ar(s, "من واجهة المنتجات، وما نخزنه (Product API)", { x: 0.55, y: 1.58, w: 5.9, h: 0.45, fontSize: 20, bold: true, color: C.text2 });
  const crates = [
    ["stock", "branch_id · product_sku · quantity"],
    ["users", "username · password_hash (scrypt) · role · branch_id · deleted_at"],
    ["branches", "id · name · location"],
  ];
  crates.forEach(([name, cols], i) => {
    const y = 2.12 + i * 1.3;
    rect(s, 6.9, y, 5.88, 1.15, H.kraftLight, { color: H.kraftDark, width: 1 }, { objectName: `crate-${name}` });
    box(s, 11.98, y + 0.22, 0.66, 0.7, { name: `crate-icon-${name}` });
    en(s, name, { x: 7.05, y: y + 0.1, w: 4.8, h: 0.38, fontSize: 17, bold: true, color: C.text2 });
    en(s, cols, { x: 7.05, y: y + 0.5, w: 4.8, h: 0.58, fontSize: 14, valign: "top", color: H.ink });
  });
  // Product label.
  rect(s, 0.55, 2.12, 5.9, 2.25, C.background1, { color: C.text2, width: 1.5 }, { objectName: "product-label" });
  barcode(s, 0.75, 2.3, 2.3, 0.6);
  en(s, "HB-LAP-1001", { x: 0.75, y: 2.95, w: 2.3, h: 0.4, fontFace: "Courier New", fontSize: 18, bold: true, color: C.text2, align: "center" });
  en(s, [
    { text: "Holberton Student Laptop 14", options: { bold: true, fontSize: 16, breakLine: true } },
    { text: "Laptops · Holberton", options: { fontSize: 14, breakLine: true } },
    { text: "799.00 USD", options: { fontSize: 14, bold: true, color: C.accent1, breakLine: true } },
    { text: "Holberton Tools Co.", options: { fontSize: 14 } },
  ], { x: 3.25, y: 2.25, w: 3.1, h: 1.65, valign: "top" });
  en(s, "name · price · category · supplier · tags · weight · description", { x: 0.75, y: 3.82, w: 5.5, h: 0.4, fontSize: 12, color: C.accent4 });
  // SKU link between the label and the stock crate.
  line(s, 6.45, 2.7, 0.45, 0, { color: C.accent1, width: 2.5 });
  s.addShape(S.OVAL, { x: 6.3, y: 2.42, w: 0.75, h: 0.56, fill: { color: C.accent1 }, line: { color: C.background1, width: 1.5 } });
  en(s, "SKU", { x: 6.3, y: 2.42, w: 0.75, h: 0.56, fontSize: 12, bold: true, color: C.background1, align: "center" });
  ar(s, "ما نخزن الاسم ولا السعر ولا الصور. نجيبها وقت العرض بطلب واحد (limit=100) للكتالوج كامل", { x: 0.55, y: 4.55, w: 5.9, h: 0.95, fontSize: 15 });

  ar(s, "قيود في القاعدة:", { x: 10.05, y: 6.12, w: 2.73, h: 0.55, fontSize: 16, bold: true, color: C.text2, valign: "middle" });
  [["CHECK (quantity >= 0)", 7.0, 2.85], ["UNIQUE (branch_id, product_sku)", 3.45, 3.35], ["deleted_at (soft delete)", 0.55, 2.7]].forEach(([t, x, w]) => {
    rect(s, x, 6.12, w, 0.55, C.background1, { color: C.text2, width: 1, dashType: "dash" });
    en(s, t, { x, y: 6.12, w, h: 0.55, fontFace: "Courier New", fontSize: 12, bold: true, color: C.text2, align: "center" });
  });
  s.addNotes("المتحدث B. القاعدة فيها ثلاث جداول بس: الفروع، والمستخدمين، والمخزون. المخزون يحفظ الفرع والـSKU والكمية فقط. الاسم والسعر والمورد تجي من الـProduct API، ونجيب الكتالوج بطلب واحد. الـSKU هو اللي يربط بينهم. والقاعدة نفسها تمنع الكمية السالبة بـCHECK، وتمنع تكرار المنتج في نفس الفرع، والحذف ناعم بـdeleted_at.");
}

// ================================================================ 6. Auth
{
  const s = contentSlide(SEC_B, "WH_LIGHT", "المصادقة والصلاحيات", 6);
  ar(s, "ثلاث طبقات في الخادم (backend)", { x: 6.9, y: 1.58, w: 5.88, h: 0.45, fontSize: 20, bold: true, color: C.text2 });
  const layers = [
    ["3", "طبقة الفرع (StockService *_for_user)", "الفرع ياخذه من حساب الموظف، مو من الفورم أو الرابط"],
    ["2", "طبقة الدور (admin_required)", "ومعها للموظف (user_required) على كل مسار\nواللي مو من حقه ياخذ رفض (403)"],
    ["1", "طبقة الدخول (Flask-Login session)", "ملف تعريف آمن (cookie HttpOnly و SameSite)\nوحماية لكل فورم (CSRF)"],
  ];
  layers.forEach(([n, head, body], i) => {
    const y = 2.1 + i * 1.42;
    rect(s, 6.9, y, 5.88, 1.32, H.kraft, { color: H.kraftDark, width: 1 }, { objectName: `layer-${n}` });
    rect(s, 7.12, y, 0.3, 1.32, H.tape);
    s.addShape(S.OVAL, { x: 12.0, y: y + 0.33, w: 0.64, h: 0.64, fill: { color: C.text2 }, line: { type: "none" } });
    en(s, n, { x: 12.0, y: y + 0.33, w: 0.64, h: 0.64, fontSize: 20, bold: true, color: C.background1, align: "center" });
    ar(s, [
      { text: head, options: { bold: true, fontSize: 16, color: H.ink, breakLine: true } },
      { text: body, options: { fontSize: 14, color: H.ink } },
    ], { x: 7.55, y: y + 0.12, w: 4.35, h: 1.08, valign: "middle" });
  });
  pallet(s, 6.9, 6.38, 5.88);

  // scrypt vs SHA256.
  rect(s, 0.55, 1.62, 5.9, 2.75, C.background1, null, { shadow: shadow(), objectName: "scrypt-card" });
  ar(s, "تشفير كلمات المرور (scrypt بدل SHA256)", { x: 0.7, y: 1.7, w: 5.6, h: 0.42, fontSize: 17, bold: true, color: C.text2 });
  const col = (x, title, color, items) => {
    rect(s, x, 2.22, 2.7, 0.42, color);
    ar(s, title, { x, y: 2.22, w: 2.7, h: 0.42, fontSize: 14, bold: true, color: C.background1, align: "center", valign: "middle" });
    items.forEach((t, i) => {
      rect(s, x, 2.78 + i * 0.5, 2.7, 0.42, THEME.colors.lt2);
      ar(s, t, { x: x + 0.05, y: 2.78 + i * 0.5, w: 2.6, h: 0.42, fontSize: 13, valign: "middle" });
    });
  };
  col(3.6, "الطريقة المعتمدة (scrypt) ✓", C.accent5, ["ملح عشوائي لكل كلمة مرور (salt)", "بطيء عمداً ويستهلك ذاكرة", "التخمين مكلف جداً"]);
  col(0.7, "الطريقة الضعيفة (SHA256) ✗", C.accent6, ["سريع: مليارات تخمين بالثانية", "بدون ملح، نفس البصمة (hash)", "جداول جاهزة تكسره (rainbow)"]);

  rect(s, 0.55, 4.55, 5.9, 1.12, C.background1, null, { shadow: shadow(), objectName: "timing-card" });
  ar(s, [
    { text: "حماية من هجوم التوقيت (timing attack)", options: { bold: true, fontSize: 16, color: C.text2, breakLine: true } },
    { text: "مستخدم غير موجود؟ نتحقق من بصمة وهمية (hash) فالوقت والرسالة نفسها", options: { fontSize: 14 } },
  ], { x: 0.7, y: 4.6, w: 5.6, h: 1.02, valign: "middle" });
  rect(s, 0.55, 5.85, 5.9, 1.12, C.background1, null, { shadow: shadow(), objectName: "session-card" });
  ar(s, [
    { text: "ليش اخترنا الجلسة بدل رمز الدخول (session بدل token)", options: { bold: true, fontSize: 16, color: C.text2, breakLine: true } },
    { text: "الحذف أو تغيير كلمة المرور يطرد المستخدم من الطلب الجاي", options: { fontSize: 14 } },
  ], { x: 0.7, y: 5.9, w: 5.6, h: 1.02, valign: "middle" });
  s.addNotes("المتحدث B. الصلاحيات كلها في الـbackend على ثلاث طبقات: أول شي لازم تكون داخل بـsession آمنة، بعدها الـdecorator يتأكد من الدور ويرجّع 403، وآخر شي طبقة الخدمة تاخذ الفرع من حساب الموظف نفسه، فما يقدر يغيّره من الفورم. كلمات المرور بـscrypt: فيها salt وبطيئة عمداً، أما SHA256 لحاله سريع جداً للتخمين وبدون salt. ولو اسم المستخدم غير موجود نشغّل hash وهمي، عشان الوقت ما يكشف إذا الحساب موجود.");
}

// ================================================================ 7. AI + MCP
pres.addSection({ title: SEC_C });
{
  const s = contentSlide(SEC_C, "WH_LIGHT", "المساعد الذكي وأدواته الثماني على الرف (AI و MCP)", 7);
  // Rack: steel uprights, orange beams.
  rect(s, 0.6, 1.68, 0.12, 5.3, C.accent4); rect(s, 6.33, 1.68, 0.12, 5.3, C.accent4);
  [1.68, 4.02, 6.78].forEach((y, i) => rect(s, 0.6, y, 5.85, 0.11, C.accent1, null, { objectName: `beam-${i}` }));
  ar(s, "من واجهة المنتجات (Product API)", { x: 0.85, y: 1.83, w: 5.35, h: 0.32, fontSize: 13, bold: true, color: C.accent4 });
  ar(s, "من قاعدة البيانات بحساب القراءة فقط (hbntory_readonly)", { x: 0.85, y: 4.16, w: 5.35, h: 0.32, fontSize: 13, bold: true, color: C.accent4 });
  const bin = (x, y, w, h, name, fontSize = 12) => {
    box(s, x, y, w, h, { name: `tool-${name}` });
    rect(s, x + 0.08, y + h * 0.42, w - 0.16, 0.42, C.background1, { color: H.kraftDark, width: 0.5 });
    en(s, name, { x: x + 0.08, y: y + h * 0.42, w: w - 0.16, h: 0.42, fontSize, bold: true, color: C.text2, align: "center" });
  };
  ["search_products", "get_product", "list_products"].forEach((n, i) => bin(0.85 + i * 1.82, 2.25, 1.74, 1.75, n));
  [["find_branches_with_product", 0.85], ["find_branches_for_order", 3.6]].forEach(([n, x]) => bin(x, 4.55, 2.65, 1.08, n));
  ["list_branches", "get_stock_by_branch", "get_low_stock"].forEach((n, i) => bin(0.85 + i * 1.82, 5.68, 1.74, 1.08, n, 10));

  const guards = [
    ["R/O", "حساب القراءة فقط", "قراءة فقط من جدولي الفروع والمخزون (branches و stock)\nوجدول المستخدمين مرفوض (users)"],
    ["SKU", "حماية من رمز المنتج المخترع (SKU)", "أي رمز ما جا من السؤال أو من نتيجة أداة، الطلب ينرفض"],
    ["∑", "أي فرع أزور؟ الحساب في الكود", "أداة الطلب (find_branches_for_order)\nتختار أقل عدد فروع وتوضّح الناقص"],
    ["MCP", "بدون استعلامات حرة (SQL)", "المساعد ما يكلّم القاعدة ولا واجهة المنتجات مباشرة، كل شي عبر الأدوات"],
  ];
  guards.forEach(([icon, head, body], i) => {
    const y = 1.68 + i * 1.33;
    rect(s, 6.9, y, 5.88, 1.18, C.background1, null, { shadow: shadow(), objectName: `guard-${i}` });
    s.addShape(S.OVAL, { x: 11.98, y: y + 0.22, w: 0.72, h: 0.72, fill: { color: C.text2 }, line: { type: "none" } });
    en(s, icon, { x: 11.98, y: y + 0.22, w: 0.72, h: 0.72, fontSize: icon.length > 2 ? 12 : 18, bold: true, color: C.accent2, align: "center" });
    ar(s, [
      { text: head, options: { bold: true, fontSize: 16, color: C.text2, breakLine: true } },
      { text: body, options: { fontSize: 14 } },
    ], { x: 7.05, y: y + 0.08, w: 4.8, h: 1.02, valign: "middle" });
  });
  s.addNotes("المتحدث C. (يرسل سؤال الديمو الأول قبل هذي الشريحة.) الـagent يجيب قائمة الأدوات من الـMCP، والنموذج يختار الأداة. 3 أدوات للمنتجات من الـAPI، و5 للمخزون من القاعدة بحساب قراءة فقط ما يشوف جدول users. لو النموذج اخترع SKU نرفض الطلب. وسؤال أي فرع أزور يحسبه الكود داخل أداة find_branches_for_order، مو النموذج.");
}

// ================================================================ 8. Decisions
{
  const s = contentSlide(SEC_C, "WH_LIGHT", "أهم القرارات وثمنها (trade-offs)", 8);
  const hdr = (t) => ({ text: arRuns(t), options: { bold: true, color: C.background1, fill: { color: C.text2 }, fontSize: 15, align: "right", rtlMode: true, valign: "middle" } });
  const cell = (t, o = {}) => ({ text: arRuns(t), options: { fontSize: 14, align: "right", rtlMode: true, valign: "middle", ...o } });
  const code = (t) => ({ text: arRuns(t), options: { fontSize: 14, bold: true, align: "center", rtlMode: true, valign: "middle", color: C.text2 } });
  const rows = [
    ["الثمن (trade-off)", "الفائدة", "الاختيار", "القرار"],
    ["كل ضغطة تحمّل صفحة كاملة", "بسيط ويشتغل بدون سكربتات في المتصفح، والصلاحيات كلها في الخادم", "رسم الصفحات في الخادم (SSR)\nبإطار فلاسك (Flask و Jinja2)", "واجهة لوحة الموظفين"],
    ["الرد يوصل كامل مرة وحدة\nبدون عرض أول بأول (streaming)", "كل سؤال مستقل، وسهل نختبره", "طلب ورد مستقل (REST)", "صفحة العميل والمساعد الذكي"],
    ["أعقد شوي من التشغيل\nكعملية داخلية (stdio)", "كل خدمة في حاويتها، وتتكلم عبر الشبكة", "اتصال عبر الشبكة\nبطريقة (Streamable HTTP)", "المساعد الذكي وخادم الأدوات"],
    ["كل نوع سؤال جديد يحتاج أداة جديدة", "أقل صلاحية، وما فيه استعلامات حرة (SQL)", "توسيع خادم الأدوات (MCP)\nبأدوات قراءة فقط", "وصول المساعد الذكي للمخزون"],
    ["البيانات تروح لخادم خارجي\nوعليه حد يومي وحد بالدقيقة", "رد بثوانٍ ونبدّل بسطر واحد", "سحابي مجاني (Groq)\nمع محلي احتياط (Ollama)", "النموذج"],
  ];
  const table = rows.map((r, i) => {
    if (i === 0) return r.map(hdr);
    const fill = { color: i % 2 ? "FFFFFF" : THEME.colors.lt2 };
    return [cell(r[0], { fill, color: C.accent6 }), cell(r[1], { fill }), { ...code(r[2]), options: { ...code(r[2]).options, fill } }, cell(r[3], { fill, bold: true, color: C.text2 })];
  });
  s.addTable(table, { x: 0.55, y: 1.72, w: 12.23, colW: [3.3, 3.65, 2.9, 2.38], rowH: [0.55, 0.82, 0.82, 0.82, 0.82, 0.82], border: { type: "solid", color: THEME.colors.accent4, pt: 0.5 }, margin: 0.08 });
  ar(s, "تفاصيل القرارات الستة عشر وبدائلها المرفوضة في ملف القرارات (docs/DECISIONS.md)", { x: 0.55, y: 6.55, w: 12.23, h: 0.4, fontSize: 13, color: C.accent4 });
  s.addNotes("المتحدث C. (خلال الدقيقة الفاصلة بعد سؤال قائمة المشتريات.) اخترنا رسم الصفحات في الخادم لأنه أبسط والصلاحيات كلها في الخادم. وطلب ورد مستقل لأن كل سؤال مستقل. والاتصال عبر الشبكة لأن كل خدمة في حاويتها. ووسّعنا خادم الأدوات بأدوات محددة بدل استعلامات حرة عشان أقل صلاحية. والنموذج الأساسي سحابي مجاني يرد بثوانٍ، والمحلي احتياط نبدّل له بسطر واحد. والثمن إن البيانات تروح لخادم خارجي وعليه حدود.");
}

// ================================================================ 9. Tests
{
  const s = contentSlide(SEC_C, "WH_LIGHT", "الاختبارات: كل شحنة مفحوصة", 9);
  ar(s, "عدد الاختبارات لكل خدمة (unit + integration)", { x: 0.55, y: 1.58, w: 5.95, h: 0.42, fontSize: 16, bold: true, color: C.text2 });
  s.addChart(pres.charts.BAR, [{ name: "tests", labels: ["client_web", "ai_service", "product_mcp_server", "backoffice"], values: [8, 106, 85, 240] }], {
    x: 0.55, y: 2.05, w: 5.95, h: 4.15, barDir: "bar", chartColors: [THEME.colors.accent1], showValue: true, dataLabelPosition: "outEnd",
    dataLabelColor: THEME.colors.dk2, dataLabelFontSize: 14, dataLabelFontBold: true, dataLabelFontFace: "+mn-lt",
    catAxisLabelColor: THEME.colors.dk2, catAxisLabelFontSize: 13, catAxisLabelFontFace: "+mn-lt",
    valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false, barGapWidthPct: 60,
    objectName: "tests-per-service",
  });
  const stats = [["439", "اختبار ناجح"], ["0", "اختبار فاشل"], ["13/13", "سيناريو حرج مغطّى"], ["80", "جاهزة خلال ثمانين ثانية\nمن نسخة نظيفة (healthy)"]];
  stats.forEach(([num, label], i) => {
    const x = i % 2 === 0 ? 9.93 : 6.9, y = i < 2 ? 1.68 : 4.0;
    rect(s, x, y, 2.85, 2.15, C.background1, { color: C.text2, width: 1.25 }, { objectName: `stat-${i}` });
    barcode(s, x + 0.2, y + 0.18, 1.2, 0.26);
    en(s, num, { x, y: y + 0.5, w: 2.85, h: 0.9, fontSize: 48, bold: true, color: i === 1 ? C.accent5 : C.accent1, align: "center" });
    ar(s, label, { x: x + 0.12, y: y + 1.42, w: 2.61, h: 0.65, fontSize: 15, align: "center" });
  });
  ar(s, "اختبارات المساعد الذكي تقارن الرد ببيانات خادم الأدوات الحقيقية، مو بنص ثابت (AI و MCP)", { x: 0.55, y: 6.35, w: 12.23, h: 0.42, fontSize: 15, color: C.text2 });
  s.addNotes("المتحدث C. عندنا 439 اختبار وكلها ناجحة: unit وintegration على PostgreSQL والـAPI الحقيقي. السيناريوهات الـ13 المطلوبة كلها لها اختبار آلي، والجدول في docs/TEST_EVIDENCE.md. وجرّبنا المشروع من الصفر من الـREADME على نسخة نظيفة، والخدمات صارت healthy في حوالي 80 ثانية.");
}

// ================================================================ 10. Next shipment
{
  const s = contentSlide(SEC_C, "WH_DARK", "لو عندنا وقت أكثر: الشحنة الجاية", 10);
  // Truck.
  rect(s, 0.7, 2.25, 4.0, 2.05, C.accent1, null, { objectName: "truck-trailer" });
  ar(s, "الشحنة الجاية", { x: 0.85, y: 2.85, w: 3.7, h: 0.8, fontSize: 28, bold: true, color: C.background1, align: "center", valign: "middle" });
  rect(s, 4.78, 2.95, 1.35, 1.35, C.accent4, null, { objectName: "truck-cab" });
  rect(s, 5.2, 3.1, 0.78, 0.5, H.steelLight);
  rect(s, 0.6, 4.3, 5.6, 0.12, H.navyLight);
  [1.05, 1.9, 3.8, 5.15].forEach((x, i) => {
    s.addShape(S.OVAL, { x, y: 4.2, w: 0.6, h: 0.6, fill: { color: H.ink }, line: { color: H.steelLight, width: 1.5 }, objectName: `wheel-${i}` });
    s.addShape(S.OVAL, { x: x + 0.2, y: 4.4, w: 0.2, h: 0.2, fill: { color: H.steelLight }, line: { type: "none" } });
  });
  hazardTape(s, 0.6, 5.0, 5.6, 0.22);

  const items = [
    ["ذاكرة للمحادثة", "يفهم الأسئلة المتتابعة"],
    ["سجل حركات المخزون", "مين أضاف أو سحب، ومتى"],
    ["عرض الرد أول بأول (streaming)", "بدل انتظار الرد كامل"],
    ["بحث عربي أذكى", "مرادفات لأسماء المنتجات"],
    ["تنبيه تلقائي للموظف", "لما يقل المخزون، ونقل بين الفروع"],
    ["نشر حقيقي", "اتصال آمن (HTTPS) ونسخ احتياطي للقاعدة"],
  ];
  items.forEach(([head, body], i) => {
    const x = i % 2 === 0 ? 9.83 : 6.75, y = 1.68 + Math.floor(i / 2) * 1.42;
    box(s, x, y, 2.95, 1.25, { name: `next-${i}` });
    rect(s, x + 0.12, y + 0.36, 2.71, 0.8, H.kraftLight, { color: H.kraftDark, width: 0.5 });
    ar(s, [
      { text: head, options: { bold: true, fontSize: 15, color: H.ink, breakLine: true } },
      { text: body, options: { fontSize: 13, color: H.ink } },
    ], { x: x + 0.18, y: y + 0.38, w: 2.59, h: 0.76, align: "center" });
  });
  ar(s, "شكراً لكم، وجاهزين لأسئلتكم", { x: 0.55, y: 5.85, w: 12.23, h: 0.75, fontSize: 30, bold: true, color: C.background1, align: "center", valign: "middle" });
  s.addNotes("المتحدث C. لو عندنا وقت أكثر: ذاكرة للمحادثة عشان يفهم الأسئلة المتتابعة، وسجل لحركات المخزون، وعرض الرد أول بأول، وبحث عربي أذكى، وتنبيه تلقائي للموظف لما يقل المخزون مع نقل بين الفروع، ونشر حقيقي. شكراً، وجاهزين للأسئلة.");
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  const themeHelper = process.env.APPLY_THEME_JS;
  if (themeHelper) {
    const { applyTheme } = require(themeHelper);
    await applyTheme(OUT, THEME);
    console.log("theme applied");
  } else {
    // Fallback: write the twelve theme colors into ppt/theme/theme1.xml ourselves.
    const fs = require("fs");
    const JSZip = require(require.resolve("jszip", { paths: [require.resolve("pptxgenjs")] }));
    const zip = await JSZip.loadAsync(fs.readFileSync(OUT));
    const slots = ["dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"];
    const scheme = `<a:clrScheme name="${THEME.name}">` + slots.map((k) => `<a:${k}><a:srgbClr val="${THEME.colors[k]}"/></a:${k}>`).join("") + "</a:clrScheme>";
    const file = "ppt/theme/theme1.xml";
    zip.file(file, (await zip.file(file).async("string")).replace(/<a:clrScheme[\s\S]*?<\/a:clrScheme>/, scheme));
    fs.writeFileSync(OUT, await zip.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
    console.log("theme colors written (fallback)");
  }
  console.log("written", OUT);
})();
