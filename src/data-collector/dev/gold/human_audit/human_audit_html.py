"""Local HTML labeling pages for the 140-article human audit (dev/gold/human_audit/ANNOTATION.md).

Pages are built from human_audit_blind.csv only, never from key/. In the browser, labels autosave to local storage
under a key per audit version (AUDIT_VERSION) and move in and out as CSV (Export / Import buttons). Every export carries
`audit_version`; files from another version (v1 files have no such column) need explicit confirmation to import.
`ingest` copies an exported CSV into dev/gold/human_audit/labels/<version>/ as a new timestamped file and never
overwrites or silently empties an earlier one. Earlier versions are kept in dev/gold/human_audit/archive/.

Run from src/data-collector:
    uv run python dev/gold/human_audit/human_audit_html.py build      # write dev/gold/human_audit/html/
    uv run python dev/gold/human_audit/human_audit_html.py ingest ~/Downloads/human_audit_v2_labels_<time>.csv
    uv run python dev/gold/human_audit/human_audit_html.py check      # progress and problems in the latest labels
    uv run python dev/gold/human_audit/human_audit_html.py selftest   # mapping, leak, CSV round-trip, Chrome tests
"""

import argparse
import csv
import hashlib
import io
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from human_audit_sample import FILES, OUT, read_csv, sha256  # noqa: E402

UI = Path(__file__).parent / "human_audit_ui"
HTML_DIR = OUT / "html"
AUDIT_VERSION = "v2"  # v1 (2026-10-23) is archived in archive/v1; bump to restart labeling with clean storage
LABELS_DIR = OUT / "labels" / AUDIT_VERSION
BLANK = LABELS_DIR / f"human_audit_{AUDIT_VERSION}_blank.csv"
ARCHIVE = OUT / "archive"
# archived files kept only on the annotator's machine (see dev/gold/human_audit/.gitignore)
ARCHIVE_LOCAL_ONLY = ("html/", "exports/human_audit_labels_20261023-170351.csv",
                      "exports/human_audit_labels_20261023-171557.csv")
PAGE_SIZE = 14
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

BASE_COLS = ["audit_id", "date", "source", "title", "url", "url_slug"]
LABEL_FIELDS = ["category", "confidence", "notes", "opened_article", "category_after_reading", "notes_after_reading",
                "title_labeled_at", "opened_at", "title_label_changed_after_opening"]
EXPORT_COLS = BASE_COLS + LABEL_FIELDS + ["audit_version"]
TEXT_COLS = ["source", "title", "url"]
CONTENT_FIELDS = LABEL_FIELDS[:6]
CATEGORIES = ["policy", "disruption", "none", "unreadable"]
CONFIDENCES = ["high", "medium", "low"]
OPENED = ["yes", "no", "unavailable"]
ENUMS = {"category": CATEGORIES, "confidence": CONFIDENCES, "opened_article": OPENED,
         "category_after_reading": CATEGORIES, "title_label_changed_after_opening": ["yes"]}

INTRO = """
<section id="intro" class="prose" hidden>
<h2>Human audit: 140 articles, 10 pages</h2>
<p>For each article, set the <b>title-only</b> label first (category, confidence, notes) from the title, source, URL
and date alone. Only then can you open the article; opening locks the title-only label. After reading, record whether
you read it and, if so, your revised category. Stage 2 is optional: leave it as "not opened" when you do not read the
article or mark "URL unavailable" when the link is dead.</p>
<p><b>Save:</b> every change autosaves in this browser. <b>Export CSV</b> after every page and before closing Chrome;
the file goes to Downloads. Then run
<code>uv run python dev/gold/human_audit/human_audit_html.py ingest &lt;file&gt;</code>
from <code>src/data-collector</code>. <b>Resume</b> in the same browser just by reopening a page, or anywhere else with
<b>Import CSV</b> and the latest export.</p>
<p><b>Rules</b> (dev/gold/GUIDELINES_v2_scope.md): relevant = could plausibly change the cost, timing, legality or
availability of goods traded across borders. <b>policy</b>: a specific government trade measure or a concrete
development in one (tariffs, bans, quotas, licences, export controls, trade remedies, trade deals and negotiations,
trade-related sanctions, customs and origin rules, trade subsidies); reactions to a named measure count.
<b>disruption</b>: a non-policy event hitting the flow of traded goods (port, canal or lane closures and congestion,
attacks on shipping, strikes, disasters or accidents hitting production or transport, input shortages, supply-driven
price moves, a major producer halting output or exports). <b>none</b>: everything else, incl. general macro and markets,
purely domestic events, sanctions that only list people or firms, politics with trade only in passing.
<b>unreadable</b>: you cannot read or understand the title at all. Category and confidence complete the title-only
stage; notes are optional (a reminder appears for low confidence). No web search for the title-only label.</p>
</section>
"""


def base_rows() -> list[dict]:
    B = read_csv(FILES["blind"])
    rows = B[BASE_COLS].to_dict("records")
    assert [r["audit_id"] for r in rows] == [f"h{i:03d}" for i in range(1, 141)], "blind CSV ids are not h001-h140"
    return rows


def dataset_id(base: list[dict]) -> str:
    return hashlib.sha256(json.dumps(base, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def page_html(data: dict, title: str, intro: str = "") -> str:
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{title}</title>\n'
            f"<style>\n{(UI / 'app.css').read_text()}</style></head>\n<body>{intro}<div id=\"app\"></div>\n"
            f'<script id="data" type="application/json">{blob}</script>\n'
            f"<script>\n{(UI / 'app.js').read_text()}</script>\n</body></html>\n")


def build(out: Path = HTML_DIR) -> list[Path]:
    base = base_rows()
    n_pages = -(-len(base) // PAGE_SIZE)
    meta = {"dataset_id": dataset_id(base), "version": AUDIT_VERSION, "n_pages": n_pages, "page_size": PAGE_SIZE,
            "rows": base}
    out.mkdir(parents=True, exist_ok=True)
    for stale in out.glob("page_*.html"):
        stale.unlink()
    paths = [out / "index.html"]
    paths[0].write_text(page_html({**meta, "page": 0}, f"Human audit {AUDIT_VERSION}", INTRO))
    for p in range(1, n_pages + 1):
        paths.append(out / f"page_{p:02d}.html")
        paths[-1].write_text(page_html({**meta, "page": p}, f"Human audit {AUDIT_VERSION} {p:02d}"))
    if out == HTML_DIR and not BLANK.exists():  # clean starting dataset: article metadata, every label blank
        BLANK.parent.mkdir(parents=True, exist_ok=True)
        with open(BLANK, "x", encoding="utf-8", newline="") as f:
            f.write(to_csv(base, {}))
    return paths


def issues(lab: dict) -> list[str]:
    """Same rules and messages as rowIssues() in human_audit_ui/app.js."""
    c, conf, opened, after = lab["category"], lab["confidence"], lab["opened_article"], lab["category_after_reading"]
    out = []
    if not c:
        return ["title-only category missing"] if conf or opened or after else []
    if c not in CATEGORIES:
        out.append(f"category '{c}' not allowed")
    if c != "unreadable" and conf not in CONFIDENCES:
        out.append("title-only confidence missing")
    if opened and opened not in OPENED:
        out.append(f"opened_article '{opened}' not allowed")
    if after and after not in CATEGORIES:
        out.append(f"category_after_reading '{after}' not allowed")
    if after and opened != "yes":
        out.append("revised category set but article not marked opened")
    if lab["title_label_changed_after_opening"] not in ("", "yes"):
        out.append("title_label_changed_after_opening must be yes or blank")
    return out


def warnings(lab: dict) -> list[str]:
    """Non-blocking reminders; same as rowWarnings() in app.js."""
    return ["low confidence: a short note would help"] if lab["category"] and lab["confidence"] == "low" \
        and not lab["notes"].strip() else []


def parse_labels(text: str, base: list[dict]) -> dict[str, dict]:
    """Validate an exported CSV against the audit sample (same checks as importCSV() in app.js)."""
    try:
        t = [r for r in csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
             if r != [] and r != [""]]
    except csv.Error as e:
        raise ValueError(f"malformed CSV: {e}") from e
    if not t:
        raise ValueError("file is empty")
    head = [h.strip() for h in t[0]]
    missing = [c for c in EXPORT_COLS if c not in head and c != "audit_version"]  # v1 files lack audit_version
    extra = [c for c in head if c not in EXPORT_COLS]
    if missing or extra:
        raise ValueError(f"columns differ from the export format (missing: {missing}; unexpected: {extra})")
    by_id = {b["audit_id"]: b for b in base}
    labels, errs = {}, []
    for k, cells in enumerate(t[1:], start=2):
        if len(cells) != len(head):
            errs.append(f"line {k}: {len(cells)} fields, expected {len(head)}")
            continue
        r = dict(zip(head, cells, strict=True))
        b = by_id.get(r["audit_id"])
        if b is None:
            errs.append(f"{r['audit_id'] or f'line {k}'}: audit_id not in the audit sample")
            continue
        if r["audit_id"] in labels:
            errs.append(f"{r['audit_id']}: duplicate row")
            continue
        errs += [f"{r['audit_id']}: {c} differs from the audit sample" for c in TEXT_COLS if r[c] != b[c]]
        labels[r["audit_id"]] = {f: r[f].strip().lower() if f in ENUMS else r[f].strip() if f.endswith("_at") else r[f]
                                 for f in LABEL_FIELDS}
    errs += [f"{b['audit_id']}: row missing" for b in base
             if b["audit_id"] not in labels and not any(e.startswith(b["audit_id"] + ":") for e in errs)]
    if errs:
        raise ValueError("\n".join(errs))
    return labels


def csv_version(text: str) -> str:
    """Same as csvVersion() in app.js: the audit_version column, or v1 for files exported before it existed."""
    t = [r for r in csv.reader(io.StringIO(text.removeprefix("\ufeff"), newline="")) if r != [] and r != [""]]
    head = [h.strip() for h in t[0]] if t else []
    if "audit_version" not in head:
        return "v1"
    j = head.index("audit_version")
    vs = {(r[j] if j < len(r) else "").strip() for r in t[1:]}
    return (vs.pop() or "unknown") if len(vs) == 1 else "mixed"


def to_csv(base: list[dict], labels: dict[str, dict], version: str = AUDIT_VERSION) -> str:
    """Byte-identical to exportCSV() in app.js."""
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    w.writerow(EXPORT_COLS)
    empty = dict.fromkeys(LABEL_FIELDS, "")
    w.writerows([[{**b, **empty, **labels.get(b["audit_id"], {}), "audit_version": version}[c] for c in EXPORT_COLS]
                 for b in base])
    return "\ufeff" + buf.getvalue()


def read_exact(path: Path) -> str:
    """File text without newline translation: CR/LF inside quoted notes must survive."""
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def lost_labels(cur: dict, new: dict) -> list[str]:
    return sorted(i for i in cur if any(cur[i][f] and not new.get(i, {}).get(f) for f in CONTENT_FIELDS))


def latest(labels_dir: Path) -> Path | None:
    files = sorted(labels_dir.glob(f"human_audit_{AUDIT_VERSION}_labels_*.csv"))
    return files[-1] if files else None


def summary(labels: dict[str, dict]) -> None:
    L = list(labels.values())
    probs = {i: issues(v) for i, v in labels.items() if issues(v)}
    print(f"  title-only labeled {sum(bool(v['category']) for v in L)}/{len(L)}, "
          f"complete {sum(bool(v['category']) and i not in probs for i, v in labels.items())}, "
          f"opened {sum(v['opened_article'] == 'yes' for v in L)}, "
          f"revised category {sum(bool(v['category_after_reading']) for v in L)}, "
          f"title label changed after opening {sum(v['title_label_changed_after_opening'] == 'yes' for v in L)}")
    for i, p in sorted(probs.items()):
        print(f"  {i}: {'; '.join(p)}")
    reminders = sorted(i for i, v in labels.items() if warnings(v))
    if reminders:
        print(f"  reminder (not an error), low confidence without a note: {', '.join(reminders)}")


def ingest(src: Path, labels_dir: Path = LABELS_DIR, allow_removals: bool = False,
           allow_version_mismatch: bool = False) -> Path | None:
    base = base_rows()
    text = read_exact(src)
    labels = parse_labels(text, base)
    v = csv_version(text)
    if v != AUDIT_VERSION and not allow_version_mismatch:
        sys.exit(f"refused: {src.name} is from audit {v}, not {AUDIT_VERSION}. Pass --allow-version-mismatch only "
                 f"if you really want {v} labels in the {AUDIT_VERSION} audit.")
    prev = latest(labels_dir)
    if prev:
        old = parse_labels(read_exact(prev), base)
        if old == labels:
            print(f"same labels as {prev.name}; nothing written")
            return None
        lost = lost_labels(old, labels)
        if lost and not allow_removals:
            sys.exit(f"refused: {len(lost)} article(s) labeled in {prev.name} would lose content: {lost[:20]}. "
                     "Import the newer CSV in the browser first, or pass --allow-removals if this is intended.")
    labels_dir.mkdir(parents=True, exist_ok=True)
    dst = labels_dir / f"human_audit_{AUDIT_VERSION}_labels_{datetime.now():%Y%m%d-%H%M%S-%f}.csv"
    with open(dst, "x", encoding="utf-8", newline="") as f:  # "x": never overwrite
        f.write(to_csv(base, labels))
    print(f"wrote {dst}")
    summary(labels)
    return dst


def check() -> None:
    prev = latest(LABELS_DIR)
    if not prev:
        print(f"no labels ingested yet in {LABELS_DIR}")
        return
    print(prev.name)
    summary(parse_labels(read_exact(prev), base_rows()))


# ------------------------------------------------------------------------------------------------- self-test


NODE_HARNESS = """
const lib = require(process.argv[2]);
let s = "";
process.stdin.on("data", d => { s += d; }).on("end", () => {
  const q = JSON.parse(s);
  let out;
  try {
    if (q.op === "cols") out = lib.EXPORT_COLS;
    else if (q.op === "export") out = lib.exportCSV(q.base, q.labels, q.version);
    else if (q.op === "version") out = lib.csvVersion(q.csv);
    else if (q.op === "plan") out = lib.planImport(q.csv, q.base, q.version, q.current);
    else if (q.op === "import") out = lib.importCSV(q.csv, q.base);
    else if (q.op === "issues") out = q.rows.map(lib.rowIssues);
    else if (q.op === "warnings") out = q.rows.map(lib.rowWarnings);
    else if (q.op === "lost") out = lib.lostLabels(q.cur, q.next);
    out = { ok: out };
  } catch (e) { out = { error: e.message }; }
  process.stdout.write(JSON.stringify(out));
});
"""
TRICKY = ['He said "hi", then left', "line 1\nline 2", "crlf\r\nline", "中文，标点；", "émoji 🚢⚓", "=SUM(A1)",
          "  spaces kept  ", ",", '"', "tab\there", "Ελληνικά Русский العربية"]


def fake_labels(base: list[dict], n: int, seed: int) -> dict[str, dict]:
    """n labeled rows (some with deliberate problems), the rest blank."""
    rng = random.Random(seed)
    out = {}
    for k, b in enumerate(base):
        lab = dict.fromkeys(LABEL_FIELDS, "")
        if k < n:
            lab.update(category=rng.choice(CATEGORIES), confidence=rng.choice(CONFIDENCES), notes=rng.choice(TRICKY),
                       title_labeled_at="2026-10-23T12:00:00.000Z")
            if rng.random() < 0.5:
                lab.update(opened_article="yes", opened_at="2026-10-23T12:01:00.000Z",
                           category_after_reading=rng.choice(CATEGORIES), notes_after_reading=rng.choice(TRICKY))
            elif rng.random() < 0.5:
                lab["opened_article"] = rng.choice(["no", "unavailable"])
        out[b["audit_id"]] = lab
    return out


def selftest() -> None:
    ok = []
    base = base_rows()
    ids = [b["audit_id"] for b in base]
    K, CB, CK = read_csv(FILES["key"]), read_csv(FILES["cal_blind"]), read_csv(FILES["cal_key"])
    manifest = json.loads(FILES["manifest"].read_text())["outputs_sha256"]

    # 1. audit sample and private key untouched; 140 unique records, disjoint from calibration; archives intact
    for k in ("blind", "key", "cal_key"):
        assert sha256(FILES[k]) == manifest[FILES[k].name], f"{FILES[k].name} changed since generation"
    ok.append("human_audit_blind.csv, human_audit_key.csv, calibration_key.csv unchanged (sha256 = manifest)")
    for m in sorted(ARCHIVE.glob("*/MANIFEST.json")):
        files = json.loads(m.read_text())["files"]
        here = {rel: f for rel, f in files.items() if (m.parent / rel).exists()}
        assert all(rel.startswith(ARCHIVE_LOCAL_ONLY) for rel in files.keys() - here), f"{m.parent.name}: files missing"
        assert all(sha256(m.parent / rel) == f["sha256"] for rel, f in here.items()), f"{m.parent.name} archive changed"
        ok.append(f"archive/{m.parent.name}: {len(here)} files match MANIFEST.json sha256"
                  + (f" ({len(files) - len(here)} local-only files absent)" if len(here) < len(files) else ""))
    if BLANK.exists():
        assert read_exact(BLANK) == to_csv(base, {}) and not any(
            any(v.values()) for v in parse_labels(read_exact(BLANK), base).values())
        ok.append(f"{BLANK.name}: 140 rows, article metadata intact, every label field blank, audit_version "
                  f"{AUDIT_VERSION}")
    assert len(set(ids)) == 140 and set(ids) == set(K.audit_id)
    assert not set(K.gold_id) & set(CK.gold_id) and not set(ids) & set(CB.audit_id)
    assert not {b["title"] for b in base} & set(CB.title)
    ok.append("140 unique audit ids, all in the key; no gold id, audit id or title shared with calibration")

    tmp = Path(tempfile.mkdtemp(prefix="human_audit_selftest_"))
    try:
        # 2. pages map 1:1 to the blind CSV and expose nothing from the key
        paths = build(tmp / "html")
        seen = []
        for p in paths:
            d = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', p.read_text(),
                                     re.DOTALL).group(1))
            assert d["rows"] == base, f"{p.name}: embedded rows differ from the blind CSV"
            if d["page"]:
                seen += ids[(d["page"] - 1) * PAGE_SIZE: d["page"] * PAGE_SIZE]
        assert len(paths) == 11 and seen == ids
        ok.append(f"index + {len(paths) - 1} pages x {PAGE_SIZE}: every page embeds the 140 blind rows exactly; "
                  "page slices cover h001-h140 once each, in order")
        blind_text = " ".join(" ".join(b.values()) for b in base)
        secrets = [g for g in set(K.gold_id) | set(CK.gold_id) if g not in blind_text]
        secrets += [n for n in set(K.ai_note) | set(CK.ai_note) if len(n) >= 12]
        tokens = ["ai_category", "ai_confidence", "ai_note", "gold_id", "stratum", "orig_weight", "final_weight",
                  "audit_cell", "cell_size", "layer1", "m_ours_rule", "m_haolin", "m_cqiao", "disruption_kw",
                  "shown_before_labeling"]
        for p in paths:
            h = p.read_text()
            leaks = [t for t in tokens if t in h] + [f"key value #{i}" for i, s in enumerate(secrets) if s in h]
            assert not leaks, f"{p.name} exposes {leaks[:5]}"
        ok.append(f"no gold id, AI note or key column name in any page ({len(secrets)} key values searched)")
        if HTML_DIR.exists():
            assert all((HTML_DIR / p.name).read_bytes() == p.read_bytes() for p in paths), "html/ is stale: rebuild"
            ok.append("dev/gold/human_audit/html/ is identical to a fresh build")

        # 3. JS and Python agree on CSV format, validation and round trips
        lib = tmp / "app.cjs"
        shutil.copy(UI / "app.js", lib)
        (tmp / "harness.js").write_text(NODE_HARNESS)

        def js(op, **kw):
            r = subprocess.run(["node", str(tmp / "harness.js"), str(lib)], input=json.dumps({"op": op, **kw}),
                               capture_output=True, text=True, check=True)
            return json.loads(r.stdout)

        assert js("cols")["ok"] == EXPORT_COLS
        full, part = fake_labels(base, 140, 1), fake_labels(base, 37, 2)
        for name, labs in (("full", full), ("partial (37/140)", part)):
            out = js("export", base=base, labels=labs, version=AUDIT_VERSION)["ok"]
            assert out == to_csv(base, labs), f"{name}: JS and Python exports differ"
            assert parse_labels(out, base) == labs, f"{name}: Python read of JS export differs"
            assert js("import", csv=out, base=base)["ok"] == labs, f"{name}: JS import of its own export differs"
            again = js("export", base=base, labels=js("import", csv=out, base=base)["ok"], version=AUDIT_VERSION)["ok"]
            assert again == out, f"{name}: repeated export differs"
        ok.append("JS export == Python writer byte for byte; export -> import -> export identical (full and partial; "
                  "quotes, commas, CR/LF newlines, CJK, emoji, leading '=', spaces)")
        assert all(parse_labels(to_csv(base, part), base)[i]["category"] == "" for i in ids[37:])
        ok.append("incomplete rows stay blank through export/import")

        # CSV written by other tools: minimal quoting, LF, no BOM, shuffled columns, upper-case enum values
        cols = EXPORT_COLS[::-1]
        buf = io.StringIO()
        w = csv.DictWriter(buf, cols, lineterminator="\n")
        w.writeheader()
        w.writerows([{**b, **full[b["audit_id"]], "category": full[b["audit_id"]]["category"].upper()} for b in base])
        assert js("import", csv=buf.getvalue(), base=base)["ok"] == full == parse_labels(buf.getvalue(), base)
        ok.append("import accepts minimal quoting, LF, no BOM, reordered columns, upper-case values")

        good = to_csv(base, part)
        lines = good.split("\r\n")
        bad_files = {
            "missing row": "\r\n".join(lines[:5] + lines[6:]),
            "duplicate row": "\r\n".join(lines + [lines[3]]),
            "edited title": good.replace(base[2]["title"], base[2]["title"] + " x", 1),
            "unknown id": good.replace('"h010"', '"h999"', 1),
            "missing column": good.replace('"notes_after_reading",', "", 1),
            "unterminated quote": good + '"h001,"oops',
        }
        for name, text in bad_files.items():
            assert "error" in js("import", csv=text, base=base), f"JS accepted {name}"
            try:
                parse_labels(text, base)
                raise AssertionError(f"Python accepted {name}")
            except ValueError:
                pass
        ok.append("JS and Python both refuse: " + ", ".join(bad_files))

        probe = [dict.fromkeys(LABEL_FIELDS, "") | p for p in (
            {}, {"notes": "only notes"}, {"confidence": "high"}, {"category": "polict", "confidence": "high"},
            {"category": "policy", "confidence": "high"}, {"category": "none", "confidence": "low", "notes": "x"},
            {"category": "none", "confidence": "high", "category_after_reading": "policy", "opened_article": "no"},
            {"category": "unreadable"}, {"category": "none", "confidence": "high", "opened_article": "maybe"},
            {"category": "disruption", "confidence": "", "notes": "x"}, {"category": "disruption", "confidence": "low"},
            {"category": "none", "confidence": "low", "notes": "  "}, {"category": "none", "confidence": "medium"})]
        probe += list(full.values()) + list(part.values())
        assert js("issues", rows=probe)["ok"] == [issues(p) for p in probe]
        assert js("warnings", rows=probe)["ok"] == [warnings(p) for p in probe]
        assert not issues(probe[4]) and not issues(probe[11]) and warnings(probe[11]) and not warnings(probe[12])
        assert js("lost", cur=full, next=part)["ok"] == lost_labels(full, part) != []
        ok.append(f"JS and Python errors and reminders agree on {len(probe)} rows (notes optional, low confidence "
                  "without a note is a reminder only); lost-label detection agrees")

        # v1 files (no audit_version column): readable, but flagged by JS and refused by ingest unless forced
        v1_files = sorted((ARCHIVE / "v1" / "exports").glob("*.csv"))
        buf = io.StringIO()
        csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\r\n").writerows(
            [EXPORT_COLS[:-1]] + [[{**b, **part[b["audit_id"]]}[c] for c in EXPORT_COLS[:-1]] for b in base])
        v1_texts = [read_exact(p) for p in v1_files] + ["\ufeff" + buf.getvalue()]
        for text in v1_texts:
            assert csv_version(text) == js("version", csv=text)["ok"] == "v1"
            plan = js("plan", csv=text, base=base, version=AUDIT_VERSION, current={})["ok"]
            assert plan["labels"] == parse_labels(text, base) and plan["fileVersion"] == "v1"
            assert any(w.startswith(f"This file is from audit v1, not {AUDIT_VERSION}") for w in plan["warnings"])
        mixed = to_csv(base, part).replace(f'"{AUDIT_VERSION}"\r\n', '"v1"\r\n', 1)
        assert csv_version(mixed) == js("version", csv=mixed)["ok"] == "mixed"
        plan = js("plan", csv=to_csv(base, part), base=base, version=AUDIT_VERSION, current=full)["ok"]
        assert plan["fileVersion"] == AUDIT_VERSION and len(plan["warnings"]) == 1 and plan["lost"]
        ok.append(f"v1 files ({len(v1_files)} archived exports + 1 synthetic) read as v1 and trigger the version "
                  "warning in JS; mixed versions detected; a same-version file only warns about lost labels")

        # 4. ingest never overwrites or silently drops labels
        ld = tmp / "labels"
        (tmp / "a.csv").write_text(to_csv(base, part), encoding="utf-8")
        more = full | {i: part[i] for i in ids[:37]}  # the 37 earlier labels plus 103 new ones
        (tmp / "b.csv").write_text(to_csv(base, more), encoding="utf-8")
        first = ingest(tmp / "a.csv", ld)
        assert first.read_bytes() == (tmp / "a.csv").read_bytes()
        assert ingest(tmp / "a.csv", ld) is None
        second = ingest(tmp / "b.csv", ld)
        try:
            ingest(tmp / "a.csv", ld)
            raise AssertionError("ingest dropped labels without --allow-removals")
        except SystemExit:
            pass
        assert sorted(ld.iterdir()) == [first, second] and first.read_bytes() == (tmp / "a.csv").read_bytes()
        for text in v1_texts:
            (tmp / "v1.csv").write_text(text, encoding="utf-8")
            try:
                ingest(tmp / "v1.csv", ld)
                raise AssertionError("ingest accepted a v1 file without --allow-version-mismatch")
            except SystemExit:
                pass
        assert sorted(ld.iterdir()) == [first, second]
        forced = ingest(tmp / "v1.csv", tmp / "forced", allow_version_mismatch=True)
        assert csv_version(read_exact(forced)) == AUDIT_VERSION
        ok.append("ingest: stores the export byte for byte, skips duplicates, refuses label loss, never overwrites, "
                  "refuses v1 files unless --allow-version-mismatch")

        # 5. real Chrome: DOM wiring, locking, storage persistence across pages and browser restarts
        if CHROME.exists():
            prof = tmp / "chrome"

            def dom(page, hash_=""):
                r = subprocess.run([str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run",
                                    "--no-default-browser-check", f"--user-data-dir={prof}", "--virtual-time-budget=3000",
                                    "--dump-dom", (tmp / "html" / page).as_uri() + hash_],
                                   capture_output=True, text=True, timeout=120, check=True)
                assert "data-error" not in r.stdout, f"{page}: JS error"
                return r.stdout

            h = dom("page_01.html")
            assert h.count("data-card=") == PAGE_SIZE and ids[0] in h and ids[PAGE_SIZE - 1] in h
            assert dom("index.html").count('href="page_') >= 10
            res = re.search(r'data-selftest="([^"]*)"', dom("page_01.html", "#selftest")).group(1)
            assert res == "pass", res
            dom("page_01.html", "#selftest-persist-write")
            res = re.search(r'data-selftest="([^"]*)"', dom("page_07.html", "#selftest-persist-read")).group(1)
            assert res == "pass", res
            assert "All: 0/140 done" in dom("index.html") and "This page: 0/14 done" in h
            res = re.search(r'data-selftest="([^"]*)"', dom("page_01.html", "#selftest-seed-v1")).group(1)
            assert res == "pass", res
            assert "All: 0/140 done" in dom("index.html"), "v1 browser labels leaked into the new version"
            assert "This page: 0/14 done" in dom("page_05.html")
            v1_index = ARCHIVE / "v1" / "html" / "index.html"
            if v1_index.exists():
                r = subprocess.run([str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run",
                                    f"--user-data-dir={prof}", "--virtual-time-budget=3000", "--dump-dom",
                                    v1_index.as_uri()], capture_output=True, text=True, timeout=120, check=True)
                assert "All: 140/140 done" in r.stdout, "archived v1 pages no longer see v1 browser labels"
            ok.append(f"Chrome headless: with all 140 v1 labels in browser storage, {AUDIT_VERSION} pages start at "
                      "0/140 (index and pages)" + ("; archived v1 pages still show the v1 labels" if v1_index.exists()
                                                   else "; archived v1 pages not present, skipped"))
            ok.append("Chrome headless: 14 cards render; Open article needs category + confidence only (not notes); "
                      "category or confidence alone stays incomplete; low confidence shows a reminder; opening locks "
                      "category and confidence; revised category starts empty and is stored separately; edits after "
                      "unlock are flagged; storage survives restart and is shared across pages")
        else:
            ok.append("SKIPPED Chrome test: Google Chrome not found")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n".join("  pass  " + c for c in ok))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    p = sub.add_parser("ingest")
    p.add_argument("csv", type=Path)
    p.add_argument("--allow-removals", action="store_true")
    p.add_argument("--allow-version-mismatch", action="store_true")
    sub.add_parser("check")
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "build":
        for path in build():
            print(path)
    elif a.cmd == "ingest":
        ingest(a.csv, allow_removals=a.allow_removals, allow_version_mismatch=a.allow_version_mismatch)
    elif a.cmd == "check":
        check()
    else:
        selftest()


if __name__ == "__main__":
    main()
