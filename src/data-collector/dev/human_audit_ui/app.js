/* Human audit labeling pages (built by dev/human_audit_html.py). Pure functions come first and are also loaded by the
   Node self-test; DOM code comes after. Labels autosave to browser storage under a per-audit-version key; the exported
   CSV is the durable copy. */
"use strict";

const EXPORT_COLS = ["audit_id", "date", "source", "title", "url", "url_slug", "category", "confidence", "notes",
  "opened_article", "category_after_reading", "notes_after_reading", "title_labeled_at", "opened_at",
  "title_label_changed_after_opening", "audit_version"];
const LABEL_FIELDS = EXPORT_COLS.slice(6, -1);
const TEXT_COLS = ["source", "title", "url"];
const STAGE1 = ["category", "confidence", "notes"];
const CONTENT_FIELDS = ["category", "confidence", "notes", "opened_article", "category_after_reading",
  "notes_after_reading"];
const CATEGORIES = ["policy", "disruption", "none", "unreadable"];
const CONFIDENCES = ["high", "medium", "low"];
const OPENED = ["yes", "no", "unavailable"];
const ENUMS = { category: CATEGORIES, confidence: CONFIDENCES, opened_article: OPENED,
  category_after_reading: CATEGORIES, title_label_changed_after_opening: ["yes"] };

function emptyLabel() { return Object.fromEntries(LABEL_FIELDS.map(f => [f, ""])); }

// Same rules and messages as issues() in human_audit_html.py.
function rowIssues(l) {
  const out = [];
  if (!l.category) {
    if (l.confidence || l.opened_article || l.category_after_reading) out.push("title-only category missing");
    return out;
  }
  if (!CATEGORIES.includes(l.category)) out.push(`category '${l.category}' not allowed`);
  if (l.category !== "unreadable" && !CONFIDENCES.includes(l.confidence)) out.push("title-only confidence missing");
  if (l.opened_article && !OPENED.includes(l.opened_article)) out.push(`opened_article '${l.opened_article}' not allowed`);
  if (l.category_after_reading && !CATEGORIES.includes(l.category_after_reading))
    out.push(`category_after_reading '${l.category_after_reading}' not allowed`);
  if (l.category_after_reading && l.opened_article !== "yes") out.push("revised category set but article not marked opened");
  if (l.title_label_changed_after_opening && l.title_label_changed_after_opening !== "yes")
    out.push("title_label_changed_after_opening must be yes or blank");
  return out;
}

// Non-blocking reminders; same as warnings() in human_audit_html.py.
function rowWarnings(l) {
  return l.category && l.confidence === "low" && !l.notes.trim() ? ["low confidence: a short note would help"] : [];
}

// Title-only stage needs category and confidence only (no confidence for unreadable); notes are optional.
function stage1Done(l) {
  return !!l.category && rowIssues(Object.assign(emptyLabel(), { category: l.category, confidence: l.confidence }))
    .length === 0;
}

function csvField(v) { return '"' + String(v == null ? "" : v).replace(/"/g, '""') + '"'; }

// Every field quoted, CRLF, UTF-8 BOM: the same bytes Python's csv.writer(QUOTE_ALL) writes.
function toCSV(rows, cols) {
  const lines = [cols.map(csvField).join(",")].concat(rows.map(r => cols.map(c => csvField(r[c])).join(",")));
  return "\ufeff" + lines.join("\r\n") + "\r\n";
}

function parseCSV(text) {
  if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
  const rows = [];
  let row = [], field = "", q = false, i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (q) {
      if (ch === '"') {
        if (text[i + 1] === '"') { field += '"'; i += 2; continue; }
        q = false; i++; continue;
      }
      field += ch; i++; continue;
    }
    if (ch === '"') { q = true; i++; continue; }
    if (ch === ",") { row.push(field); field = ""; i++; continue; }
    if (ch === "\r" || ch === "\n") {
      row.push(field); rows.push(row); row = []; field = "";
      i += ch === "\r" && text[i + 1] === "\n" ? 2 : 1;
      continue;
    }
    field += ch; i++;
  }
  if (q) throw new Error("unterminated quoted field");
  if (field !== "" || row.length) { row.push(field); rows.push(row); }
  return rows.filter(r => !(r.length === 1 && r[0] === ""));
}

function exportCSV(base, labels, version) {
  return toCSV(base.map(b => Object.assign({}, b, emptyLabel(), labels[b.audit_id] || {}, { audit_version: version })),
    EXPORT_COLS);
}

// Audit version a CSV comes from: its audit_version column, or "v1" for files exported before that column existed.
function csvVersion(text) {
  const t = parseCSV(text), j = t.length ? t[0].map(h => h.trim()).indexOf("audit_version") : -1;
  if (j < 0) return "v1";
  const vs = [...new Set(t.slice(1).map(r => (r[j] || "").trim()))];
  return vs.length === 1 ? vs[0] || "unknown" : "mixed";
}

// Validates a CSV against the audit sample and returns {audit_id: label}; throws listing every problem.
// audit_version may be missing (v1 files); csvVersion() reports it.
function importCSV(text, base) {
  const t = parseCSV(text);
  if (!t.length) throw new Error("file is empty");
  const head = t[0].map(h => h.trim());
  const missing = EXPORT_COLS.filter(c => !head.includes(c) && c !== "audit_version");
  const extra = head.filter(c => !EXPORT_COLS.includes(c));
  if (missing.length || extra.length)
    throw new Error(`columns differ from the export format (missing: ${missing.join(", ") || "-"}; ` +
      `unexpected: ${extra.join(", ") || "-"})`);
  const byId = new Map(base.map(b => [b.audit_id, b]));
  const labels = {}, errs = [];
  t.slice(1).forEach((cells, k) => {
    if (cells.length !== head.length) { errs.push(`line ${k + 2}: ${cells.length} fields, expected ${head.length}`); return; }
    const r = Object.fromEntries(head.map((h, j) => [h, cells[j]]));
    const b = byId.get(r.audit_id);
    if (!b) { errs.push(`${r.audit_id || "line " + (k + 2)}: audit_id not in the audit sample`); return; }
    if (labels[r.audit_id]) { errs.push(`${r.audit_id}: duplicate row`); return; }
    TEXT_COLS.forEach(c => { if (r[c] !== b[c]) errs.push(`${r.audit_id}: ${c} differs from the audit sample`); });
    const l = emptyLabel();
    LABEL_FIELDS.forEach(f => { l[f] = ENUMS[f] ? r[f].trim().toLowerCase() : f.endsWith("_at") ? r[f].trim() : r[f]; });
    labels[r.audit_id] = l;
  });
  base.forEach(b => { if (!labels[b.audit_id] && !errs.some(e => e.startsWith(b.audit_id + ":"))) errs.push(`${b.audit_id}: row missing`); });
  if (errs.length) throw new Error(errs.slice(0, 20).join("\n") + (errs.length > 20 ? `\n... ${errs.length - 20} more` : ""));
  return labels;
}

// Ids that have some label content in `cur` and lose it in `next`.
function lostLabels(cur, next) {
  return Object.keys(cur).filter(id => CONTENT_FIELDS.some(f => cur[id][f] && !(next[id] && next[id][f]))).sort();
}

// Everything the Import button needs to decide: parsed labels plus warnings (other audit version, labels lost).
function planImport(text, base, version, current) {
  const labels = importCSV(text, base), fileVersion = csvVersion(text), lost = lostLabels(current, labels);
  const warnings = [];
  if (fileVersion !== version)
    warnings.push(`This file is from audit ${fileVersion}, not ${version}. Importing it copies ${fileVersion} labels ` +
      `into the ${version} audit.`);
  if (lost.length) warnings.push(`${lost.length} article(s) labeled here would lose content: ${lost.slice(0, 12).join(", ")}`);
  return { labels, fileVersion, lost, warnings };
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { EXPORT_COLS, rowIssues, rowWarnings, stage1Done, toCSV, parseCSV, exportCSV, csvVersion, importCSV,
    lostLabels, planImport };
} else {
  document.addEventListener("DOMContentLoaded", init);
}

/* ---------------------------------------------------------------- DOM ---------------------------------------------- */

let DATA, KEY, PAGE_ROWS;
const unlocked = new Set();

function loadState() {
  try {
    const s = JSON.parse(localStorage.getItem(KEY));
    if (s && s.labels) return s;
  } catch (e) { /* storage blocked or corrupt: start empty, the CSV export is the durable copy */ }
  return { labels: {}, exported_at: "", changes: 0 };
}

function saveState(s) {
  try { localStorage.setItem(KEY, JSON.stringify(s)); return true; } catch (e) {
    banner("Browser storage is not available: your changes are NOT saved. Export a CSV now.", true);
    return false;
  }
}

function labelOf(s, id) { return Object.assign(emptyLabel(), s.labels[id] || {}); }

// Re-reads storage before every write, so edits made in another open tab are kept.
function update(id, patch) {
  const s = loadState(), l = labelOf(s, id), now = new Date().toISOString();
  if (STAGE1.some(f => f in patch && patch[f] !== l[f])) {
    l.title_labeled_at = now;
    if (l.opened_at) l.title_label_changed_after_opening = "yes";
  }
  Object.assign(l, patch);
  if (l.opened_article === "yes" && !l.opened_at) l.opened_at = now;
  s.labels[id] = l;
  s.changes = (s.changes || 0) + 1;
  saveState(s);
  refresh(id);
}

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  Object.entries(attrs || {}).forEach(([k, v]) => {
    if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  });
  kids.flat().forEach(k => e.append(k instanceof Node ? k : document.createTextNode(k)));
  return e;
}

function radios(id, field, values) {
  return el("div", { class: "group" }, el("span", { class: "lbl" }, field.replace(/_/g, " ")),
    values.map(v => el("label", {}, el("input", { type: "radio", name: `${id}-${field}`, value: v,
      "data-field": field, onchange: () => update(id, { [field]: v }) }), " " + v)));
}

function textBox(id, field, placeholder) {
  return el("div", { class: "group" }, el("span", { class: "lbl" }, field.replace(/_/g, " ")),
    el("textarea", { "data-field": field, placeholder, oninput: e => update(id, { [field]: e.target.value }) }));
}

function openArticle(id, navigate) {
  const l = labelOf(loadState(), id);
  if (!stage1Done(l)) { alert("Set the title-only category and confidence before opening the article."); return; }
  if (navigate) window.open(PAGE_ROWS.find(r => r.audit_id === id).url, "_blank", "noopener");
  update(id, { opened_article: "yes" });
}

function card(r) {
  const id = r.audit_id, hasUrl = /^https?:\/\//.test(r.url);
  return el("article", { class: "card", id, "data-card": id },
    el("header", {}, el("span", {}, id), el("span", { class: "badge" })),
    el("h2", { class: "title" }, r.title),
    el("div", { class: "meta" }, `${r.source} · ${r.date}`),
    el("div", { class: "url" }, `URL words: ${r.url_slug || "-"}`),
    el("div", { class: "url" }, r.url),
    el("div", { class: "stages" },
      el("section", { class: "stage s1" }, el("h3", {}, "1. Title only"),
        radios(id, "category", CATEGORIES), radios(id, "confidence", CONFIDENCES),
        textBox(id, "notes", "optional; a short note helps when confidence is low"),
        el("div", { class: "lockrow" })),
      el("section", { class: "stage s2" }, el("h3", {}, "2. After reading (optional)"),
        el("div", { class: "group" },
          el("button", { class: "open", type: "button", onclick: () => openArticle(id, true) }, "Open article ↗"),
          el("span", { class: "hint" }, hasUrl ? "" : "no usable URL")),
        el("div", { class: "group" }, el("span", { class: "lbl" }, "opened article"),
          el("select", { "data-field": "opened_article", onchange: e => update(id, { opened_article: e.target.value }) },
            el("option", { value: "" }, "not opened (title only)"), el("option", { value: "yes" }, "yes, read it"),
            el("option", { value: "no" }, "no, chose not to read"), el("option", { value: "unavailable" }, "URL unavailable"))),
        radios(id, "category_after_reading", CATEGORIES),
        el("button", { type: "button", class: "clear", onclick: () => update(id, { category_after_reading: "" }) },
          "clear revised category"),
        textBox(id, "notes_after_reading", "optional"))),
    el("ul", { class: "issues" }), el("ul", { class: "warnings" }));
}

function refresh(id) {
  const s = loadState();
  (id ? [id] : PAGE_ROWS.map(r => r.audit_id)).forEach(i => syncCard(i, labelOf(s, i)));
  header(s);
}

function syncCard(id, l) {
  const c = document.getElementById(id);
  if (!c) return;
  const locked = !!l.opened_at && !unlocked.has(id), issues = rowIssues(l), done = stage1Done(l);
  c.querySelectorAll("input[type=radio]").forEach(i => { i.checked = l[i.dataset.field] === i.value; });
  c.querySelectorAll("textarea, select").forEach(i => {
    if (document.activeElement !== i) i.value = l[i.dataset.field];
  });
  c.querySelectorAll(".s1 input, .s1 textarea").forEach(i => { i.disabled = locked; });
  c.querySelector(".s1").classList.toggle("locked", locked);
  c.querySelectorAll("[data-field=category_after_reading], [data-field=notes_after_reading], .clear")
    .forEach(i => { i.disabled = l.opened_article !== "yes"; });
  c.querySelector(".open").disabled = !done || !/^https?:\/\//.test(PAGE_ROWS.find(r => r.audit_id === id).url);
  c.querySelector("select[data-field=opened_article]").disabled = !done && !l.opened_article;
  const lock = c.querySelector(".lockrow");
  lock.replaceChildren();
  if (locked) {
    lock.append("Locked: the article was opened. ", el("button", { type: "button", onclick: () => {
      if (confirm("Change the title-only label after reading? The row will be flagged " +
        "title_label_changed_after_opening = yes.")) { unlocked.add(id); refresh(id); }
    } }, "edit title-only label"));
  } else if (l.title_label_changed_after_opening) lock.append("Title-only label was changed after opening.");
  const b = c.querySelector(".badge");
  const [cls, txt] = !l.category && !issues.length ? ["todo", "to do"] : issues.length ? ["fix", "needs fix"]
    : l.opened_article === "yes" ? ["read", "read"] : ["title", "title only"];
  b.className = "badge " + cls; b.textContent = txt;
  c.querySelector(".issues").replaceChildren(...issues.map(m => el("li", {}, m)));
  c.querySelector(".warnings").replaceChildren(...rowWarnings(l).map(m => el("li", {}, m)));
}

function counts(s, rows) {
  const ls = rows.map(r => labelOf(s, r.audit_id));
  return { n: rows.length, labeled: ls.filter(l => l.category).length,
    done: ls.filter(l => l.category && !rowIssues(l).length).length,
    fix: ls.filter(l => rowIssues(l).length).length, read: ls.filter(l => l.opened_article === "yes").length };
}

function header(s) {
  const all = counts(s, DATA.rows), here = counts(s, PAGE_ROWS);
  const p = document.querySelector(".progress");
  p.textContent = (DATA.page ? `This page: ${here.done}/${here.n} done. ` : "") +
    `All: ${all.done}/${all.n} done, ${all.fix} need fixing, ${all.read} opened. ` +
    `Unexported changes: ${s.changes || 0}` + (s.exported_at ? ` (last export ${s.exported_at.slice(0, 16).replace("T", " ")} UTC)` : "");
  if (DATA.page === 0) indexTable(s);
}

function banner(msg, bad) {
  const b = document.querySelector(".banner");
  b.textContent = msg; b.classList.toggle("bad", !!bad);
}

function doExport() {
  const s = loadState(), csv = exportCSV(DATA.rows, s.labels, DATA.version);
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace("T", "-").slice(0, 15);
  const name = `human_audit_${DATA.version}_labels_${stamp}.csv`;
  const a = el("a", { href: URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" })), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  s.exported_at = new Date().toISOString(); s.changes = 0;
  saveState(s); refresh();
  banner(`Exported ${name} to your Downloads folder.`);
}

function doImport(file) {
  const fr = new FileReader();
  fr.onload = () => {
    const s = loadState();
    let plan;
    try { plan = planImport(fr.result, DATA.rows, DATA.version, s.labels); } catch (e) {
      alert("Import refused, nothing changed:\n\n" + e.message); return;
    }
    const labels = plan.labels, n = Object.values(labels).filter(l => l.category).length;
    const msg = `Replace all ${DATA.version} labels in this browser with ${file.name} (${n}/${DATA.rows.length} labeled)?` +
      plan.warnings.map(w => "\n\nWARNING: " + w).join("");
    if (plan.fileVersion !== DATA.version) {
      if (prompt(msg + `\n\nType ${plan.fileVersion} to import it anyway.`) !== plan.fileVersion) {
        banner("Import cancelled, nothing changed."); return;
      }
    } else if (!confirm(msg)) return;
    saveState({ labels, exported_at: s.exported_at, changes: 0, imported_from: file.name,
      imported_at: new Date().toISOString() });
    unlocked.clear(); refresh();
    banner(`Imported ${file.name}.`);
  };
  fr.readAsText(file, "utf-8");
}

// Clears this audit version's browser storage only (other versions keep theirs).
function doReset() {
  const n = Object.values(loadState().labels).filter(l => l.category).length, word = `RESET ${DATA.version}`;
  if (prompt(`Delete the ${n} ${DATA.version} label(s) stored in this browser? Export a CSV first. Storage of other ` +
    `audit versions is not touched.\n\nType ${word} to confirm.`) !== word) return;
  localStorage.removeItem(KEY); unlocked.clear(); refresh();
  banner(`Browser storage for audit ${DATA.version} cleared.`);
}

function pageFile(n) { return `page_${String(n).padStart(2, "0")}.html`; }

function topBar() {
  const nav = el("nav", {}, el("a", { href: "index.html" }, "Index"));
  if (DATA.page > 1) nav.append(el("a", { href: pageFile(DATA.page - 1) }, "← Prev"));
  if (DATA.page && DATA.page < DATA.n_pages) nav.append(el("a", { href: pageFile(DATA.page + 1) }, "Next →"));
  const file = el("input", { type: "file", accept: ".csv,text/csv", style: "display:none",
    onchange: e => { if (e.target.files[0]) doImport(e.target.files[0]); e.target.value = ""; } });
  return el("div", { class: "top" },
    el("strong", {}, `Audit ${DATA.version} · ` + (DATA.page ? `Page ${DATA.page}/${DATA.n_pages}` : "Index")),
    nav, el("span", { class: "progress" }), el("span", { class: "spacer" }),
    el("button", { class: "primary", type: "button", onclick: doExport }, "Export CSV"),
    el("button", { type: "button", onclick: () => file.click() }, "Import CSV"), file,
    DATA.page ? "" : el("button", { type: "button", onclick: doReset }, `Reset ${DATA.version} browser labels`));
}

function indexTable(s) {
  const t = document.querySelector("#pages tbody");
  t.replaceChildren(...Array.from({ length: DATA.n_pages }, (_, k) => {
    const rows = DATA.rows.slice(k * DATA.page_size, (k + 1) * DATA.page_size), c = counts(s, rows);
    return el("tr", {}, el("td", {}, el("a", { href: pageFile(k + 1) }, `Page ${k + 1}`)),
      el("td", {}, `${rows[0].audit_id}-${rows[rows.length - 1].audit_id}`), el("td", {}, `${c.done}/${c.n}`),
      el("td", {}, String(c.fix)), el("td", {}, String(c.read)));
  }));
}

function init() {
  window.addEventListener("error", e => { document.body.dataset.error = e.message; });
  DATA = JSON.parse(document.getElementById("data").textContent);
  const mode = location.hash.slice(1);
  // v1 pages used "human_audit:<dataset_id>" with no version; every later version gets its own key
  KEY = `human_audit:${DATA.dataset_id}:${DATA.version}` + (mode.startsWith("selftest") ? ":selftest" : "");
  PAGE_ROWS = DATA.page ? DATA.rows.slice((DATA.page - 1) * DATA.page_size, DATA.page * DATA.page_size) : [];
  const app = document.getElementById("app");
  app.append(topBar(), el("div", { class: "banner" }));
  if (DATA.page) {
    app.append(el("main", {}, PAGE_ROWS.map(card), el("div", { class: "pager" },
      DATA.page > 1 ? el("a", { href: pageFile(DATA.page - 1) }, "← Previous page") : el("span"),
      DATA.page < DATA.n_pages ? el("a", { href: pageFile(DATA.page + 1) }, "Next page →") : el("span"))));
  } else {
    const intro = document.getElementById("intro");
    app.append(el("main", {}, intro, el("table", { id: "pages" }, el("thead", {}, el("tr", {},
      ["Page", "Articles", "Done", "Need fixing", "Opened"].map(h => el("th", {}, h)))), el("tbody"))));
    intro.hidden = false;
  }
  window.addEventListener("storage", e => { if (e.key === KEY) refresh(); });
  refresh();
  if (mode.startsWith("selftest")) selfTest(mode);
}

/* In-browser check of the DOM wiring, run by `human_audit_html.py selftest` in headless Chrome. It uses its own
   storage key, so it never touches real labels. Result goes to <body data-selftest>. */
function selfTest(mode) {
  const fail = [], check = (ok, msg) => { if (!ok) fail.push(msg); };
  try {
    if (mode === "selftest-seed-v1") {
      // simulates the v1 labels already in the annotator's Chrome: all 140 labeled under the v1 key
      const labels = Object.fromEntries(DATA.rows.map(r => [r.audit_id,
        Object.assign(emptyLabel(), { category: "none", confidence: "high" })]));
      localStorage.setItem("human_audit:" + DATA.dataset_id, JSON.stringify({ labels, exported_at: "", changes: 0 }));
      check(localStorage.getItem(`human_audit:${DATA.dataset_id}:${DATA.version}`) === null, "v2 key already set");
    } else if (mode === "selftest-persist-read") {
      check(labelOf(loadState(), DATA.rows[0].audit_id).notes === "persisted 中文", "label did not persist");
    } else {
      localStorage.removeItem(KEY); refresh();
      const id = PAGE_ROWS[0].audit_id, c = document.getElementById(id), q = s => c.querySelector(s);
      const st = () => labelOf(loadState(), id);
      check(q(".open").disabled, "open enabled before stage 1");
      q("input[data-field=category][value=policy]").click();
      q("input[data-field=confidence][value=high]").click();
      check(stage1Done(st()) && !q(".open").disabled && q(".badge").textContent === "title only",
        "open not enabled by category + confidence without notes");
      const ta = q("textarea[data-field=notes]");
      ta.value = 'tariff, "quoted"\nline 2 中文 🚢'; ta.dispatchEvent(new Event("input"));
      check(st().notes === ta.value && st().title_labeled_at, "notes not saved");
      check(q("input[data-field=category_after_reading]").disabled, "revised category enabled before opening");
      openArticle(id, false);
      check(st().opened_article === "yes" && st().opened_at, "opening not recorded");
      check(q("input[data-field=category][value=none]").disabled && q("input[data-field=confidence][value=low]").disabled,
        "category/confidence not locked after opening");
      check(![...c.querySelectorAll("input[data-field=category_after_reading]")].some(i => i.checked)
        && st().category_after_reading === "", "revised category prefilled");
      q("input[data-field=category][value=none]").click();
      check(st().category === "policy" && !st().title_label_changed_after_opening, "locked stage 1 changed");
      q("input[data-field=category_after_reading][value=disruption]").click();
      check(st().category_after_reading === "disruption" && st().category === "policy", "revised category wrong");
      unlocked.add(id); refresh(id);
      q("input[data-field=category][value=disruption]").click();
      check(st().title_label_changed_after_opening === "yes", "post-opening change not flagged");
      const blank = PAGE_ROWS[1].audit_id;
      check(document.getElementById(blank).querySelector(".badge").textContent === "to do", "blank row not to do");
      const c3 = document.getElementById(PAGE_ROWS[2].audit_id), q3 = s => c3.querySelector(s);
      q3("input[data-field=category][value=none]").click();
      check(q3(".open").disabled && q3(".badge").textContent === "needs fix", "category without confidence accepted");
      q3("input[data-field=confidence][value=low]").click();
      check(!q3(".open").disabled && q3(".badge").textContent === "title only"
        && q3(".warnings").textContent.includes("low confidence"), "low confidence without note not a reminder");
      const c4 = document.getElementById(PAGE_ROWS[3].audit_id), q4 = s => c4.querySelector(s);
      q4("input[data-field=confidence][value=high]").click();
      check(q4(".open").disabled && q4(".badge").textContent === "needs fix", "confidence without category accepted");
      const s = loadState(), csv = exportCSV(DATA.rows, s.labels, DATA.version), back = importCSV(csv, DATA.rows);
      check(csvVersion(csv) === DATA.version, "export not tagged with the audit version");
      check(JSON.stringify(back[id]) === JSON.stringify(labelOf(s, id)), "export/import changed the label");
      check(exportCSV(DATA.rows, back, DATA.version) === csv, "repeated export differs");
      check(document.querySelectorAll("[data-card]").length === PAGE_ROWS.length, "card count");
      if (mode === "selftest-persist-write") {
        localStorage.removeItem(KEY); update(id, { notes: "persisted 中文" });
      } else localStorage.removeItem(KEY);
    }
  } catch (e) { fail.push("exception: " + e.message); }
  document.body.dataset.selftest = fail.length ? "fail: " + fail.join("; ") : "pass";
}
