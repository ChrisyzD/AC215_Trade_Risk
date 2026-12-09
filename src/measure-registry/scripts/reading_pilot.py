"""Pilot of docs/official-verification/PLAN_READING.md: a model reads about 40 official documents, before any labels.

    uv run python scripts/reading_pilot.py sample      # the development documents -> tests/eval/reading/dev_pilot.txt
    export GOOGLE_CLOUD_PROJECT=...                     # Vertex AI, Application Default Credentials
    uv run --with google-genai==2.32.0 python scripts/reading_pilot.py run [--version v1|v2|v3|v4] [--only ID ...] [--set dev]
    uv run --with google-genai==2.32.0 python scripts/reading_pilot.py pdf ID ... [--pages 9-18]
    uv run python scripts/reading_pilot.py compare [--variant text|v2]   # the model's checked values beside the rules'
    uv run python scripts/reading_pilot.py export --out DIR [--only ID ...]   # each document as a labeller reads it
    uv run python scripts/reading_pilot.py labels --dir DIR   # labels beside reading-v2, reading-v1 and the rules

`run` asks reading-v4 by default, the variant chosen for the test (variant `v4`: countries, the roles of the goods
lists, rates, dates; the codes stay with the rules); `--version v1`, `v2` and `v3` are the earlier rounds' readings
(variants `text`, `v2`, `v3`). `--set dev` reads the labels' development documents; a test document is read only with
`--open-test`, for the one scoring.

Readings, the ledger and the downloaded PDFs live in tests/eval/reading/pilot/ (not in git). Nothing here writes to
the official folder: the rules' values are read with documents.load() from the raw archive, as official-build reads
them, and the archive is only read. The ledger refuses calls once its total reaches --cap (USD).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from trade_risk_registry.official import documents, net
from trade_risk_registry.official import reading as rd
from trade_risk_registry.official import text as tx

HERE = Path(__file__).resolve().parent.parent          # src/measure-registry
REPO = HERE.parent.parent
EVAL = HERE / "tests" / "eval" / "reading"
DEV = EVAL / "dev_pilot.txt"
OUT = EVAL / "pilot"
RAW = Path(os.environ.get("OFFICIAL_DIR") or REPO / "data" / "official") / "raw"
CAP = 15.0             # USD, the whole experiment's Vertex AI spend (the ledger's total): raised from 10 on 2026-12-09

# The development documents: chosen by hand to spread over the sources, the legal bases and the kinds of step, with
# long annexes, annexes printed as images, and documents behind the record's "needs review" reasons. A White House
# post and its Federal Register printing are one act: the twin of each document is listed with it, and neither may
# enter the sealed test sample.
SAMPLE = [
    ("fr:2025-00258", "adcvd-ita", "AD initiation: scope with HTS numbers; deadlines counted in days"),
    ("fr:2025-00657", "adcvd-ita", "CVD initiation"),
    ("fr:2025-03639", "adcvd-ita", "AD preliminary determination: margins in a table"),
    ("fr:2025-18885", "adcvd-ita", "AD preliminary determination (Vietnam)"),
    ("fr:2026-08042", "adcvd-ita", "final affirmative determination"),
    ("fr:2025-04764", "adcvd-ita", "AD orders on three countries"),
    ("fr:2025-02001", "adcvd-ita", "CVD orders on three countries; its measures are flagged country_unknown"),
    ("fr:2025-09690", "adcvd-ita", "postponement of a preliminary determination"),
    ("fr:2026-11349", "adcvd-ita", "termination of a CVD investigation"),
    ("fr:2025-07458", "adcvd-itc", "USITC institution: five countries, conference"),
    ("fr:2025-16339", "adcvd-itc", "USITC final-phase schedule: hearing and filing deadlines"),
    ("fr:2026-24461", "adcvd-itc", "USITC negative final determinations"),
    ("fr:2025-16191", "s232", "BIS investigation, request for comments (wind turbines)"),
    ("fr:2025-07676", "s232", "BIS inclusions procedures (rule)"),
    ("wh:2025-10-adjusting-imports-of-medium-and-heavy-duty-vehicles-medium-a-ab7e3218", "s232",
     "trucks proclamation with a 57k-character annex"),
    ("fr:2025-05930", "s232", "automobiles proclamation: Annex I printed as images; measure has goods only in shared documents"),
    ("wh:2026-10-adjusting-imports-of-robotics-industrial-machinery-and-their-7e29ba76", "s232",
     "robotics proclamation: decided without a start time"),
    ("wh:2026-04-adjusting-imports-of-pharmaceuticals-and-pharmaceutical-ingr-5fab50de", "s232",
     "pharmaceuticals proclamation with annexes; several start times"),
    ("fr:2025-01074", "s232", "CBP proposed rule, 156k characters"),
    ("csms:70054007", "s232", "CBP message: pharmaceuticals guidance"),
    ("fr:2025-13498", "s301", "USTR initiation (Brazil): hearing, comments"),
    ("fr:2026-24543", "s301", "USTR determination and proposed action: annex printed as images"),
    ("fr:2026-15181", "s301", "USTR notice of actions, 171k characters; several start times"),
    ("fr:2025-19873", "s301", "USTR modification (ships)"),
    ("wh:2026-07-actions-by-the-united-states-in-the-investigations-under-sec-b46eb24c", "s301",
     "presidential Section 301 action with a 193k-character annex of rates by country"),
    ("csms:69990649", "s301", "CBP message: Section 301 China conforming amendment"),
    ("fr:2025-21715", "s201", "USITC safeguard institution: hearings"),
    ("fr:2026-09809", "s201", "USTR request for comments and hearing on the safeguard remedy"),
    ("wh:2026-07-to-facilitate-positive-adjustment-to-competition-from-import-76c57d30", "s201",
     "quartz safeguard proclamation with annex"),
    ("wh:2025-04-regulating-imports-with-a-reciprocal-tariff-to-rectify-trade-4650c661", "ieepa",
     "reciprocal tariff order with Annexes I-III (codes without dots); several start times"),
    ("wh:2025-02-imposing-duties-to-address-the-synthetic-opioid-supply-chain-c31bbe03", "ieepa",
     "first IEEPA order on China"),
    ("fr:2025-02512", "ieepa", "short amendment order (China)"),
    ("fr:2025-07325", "ieepa", "CBP implementation notice (a known miss of the grouping)"),
    ("fr:2026-03832", "ieepa", "Ending Certain Tariff Actions: ends many measures"),
    ("wh:2025-04-clarification-of-exceptions-under-executive-order-14257-of-a-7a9a6b74", "ieepa",
     "memorandum clarifying exceptions (no FR twin)"),
    ("wh:2026-07-imposing-additional-duties-to-offset-canadian-discrimination-f19e6ac6", "s338",
     "Section 338 duty on Canada with a 54k-character annex"),
    ("fr:2026-17294", "s338", "temporary suspension: moves the start"),
    ("csms:70314289", "s338", "CBP message with its HTS list attached"),
    ("csms:69915227", "s338", "CBP message the rules hold in scope: an ACE error-dictionary update"),
    ("fr:2026-03824", "s122", "Section 122 surcharge: annexes printed as images in the FR"),
    ("wh:2026-02-ensuring-affordable-beef-for-the-american-consumer-cda2dafc", "other",
     "beef proclamation with annex: decided without a start time"),
    ("fr:2025-19846", "export_control", "BIS rule suspending an export-control expansion"),
]

BASIS = {"section_232": "s232", "section_301": "s301", "section_201": "s201", "section_122": "s122",
         "section_338": "s338", "ieepa": "ieepa", "antidumping": "adcvd", "countervailing": "adcvd",
         "export_controls": "export_control", "other": "other"}
# the model's step and the rules' stage of a document: which pairs say the same thing
STEP_STAGE = {"initiates": {"proposal"}, "proposes": {"proposal"}, "decides": {"passed", "in_force"},
              "sets_start": {"passed"}, "suspends": {"passed"}, "ends": {"ended"},
              "filing_guidance": {"in_force", "procedural"}, "none": {"procedural"}}
DEADLINE_KIND = {"comments_close": "comments_close", "hearing": "hearing", "hearing_requests_close":
                 "hearing_requests_close", "commerce_preliminary": "determination_due",
                 "commerce_final": "determination_due"}


def log(*a) -> None:
    print(*a, file=sys.stderr, flush=True)


def safe(doc_id: str) -> str:
    return doc_id.replace(":", "_").replace("/", "_")


def dev_ids() -> list[str]:
    return [x.split()[0] for x in DEV.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")
            and "\ttwin-of\t" not in x]


def sample() -> list[tuple[str, str, list[str]]]:
    """The labels' sample (tests/eval/reading/sample.tsv, drawn by reading_labels.py): doc_id, dev or test, twins."""
    path = EVAL / "sample.tsv"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    cells = [x.split("\t") for x in lines if x.strip() and not x.startswith("#")]
    return [(c[0], c[1], [t for t in (c[9] if len(c) > 9 else "").split(",") if t]) for c in cells]


def unsealed(ids: list[str], open_test: bool) -> list[str]:
    """The ids, unless one is a test document of the labels' sample or its twin: those are read once, for the scoring."""
    test = {i for doc_id, name, twins in sample() if name == "test" for i in (doc_id, *twins)}
    if not open_test and test & set(ids):
        sys.exit(f"{len(test & set(ids))} of these are test documents of the labels' sample (or their twins): "
                 "they are read only with --open-test, for the one scoring")
    return ids


_ROWS: dict | None = None


def rows() -> dict[str, dict]:
    global _ROWS
    if _ROWS is None:
        t = time.time()
        _ROWS = {r["doc_id"]: r for r in documents.load(RAW)}
        log(f"rules: {len(_ROWS)} documents read from {RAW} in {time.time() - t:.0f} s")
    return _ROWS


_ATT: dict | None = None


def attached(doc_id: str) -> list[dict]:
    global _ATT
    if _ATT is None:
        _ATT = documents.attachments(RAW)
    return _ATT.get(doc_id, [])


# ---------------------------------------------------------------- sample

def cmd_sample(_args) -> None:
    by = rows()
    lines = ["# Development documents of the PLAN_READING pilot (2026-12-07): read by the model and by hand while the",
             "# reader was built. Never in the sealed test sample, and neither is a twin (the same act's other printing).",
             "# doc_id<TAB>stratum<TAB>why  |  twin<TAB>twin-of<TAB>doc_id"]
    for doc_id, stratum, why in SAMPLE:
        r = by[doc_id]
        assert r.get("instrument"), f"{doc_id} is not in scope"
        lines.append(f"{doc_id}\t{stratum}\t{why}")
    for doc_id, _, _ in SAMPLE:
        for twin in by[doc_id].get("same_as") or []:
            lines.append(f"{twin}\ttwin-of\t{doc_id}")
    DEV.parent.mkdir(parents=True, exist_ok=True)
    DEV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"{len(SAMPLE)} documents and their twins -> {DEV}")


# ---------------------------------------------------------------- run

VERSIONS = {"v1": rd.V1, "v2": rd.V2, "v3": rd.V3, "v4": rd.V4}
VARIANT = {rd.V1: "text", rd.V2: "v2", rd.V3: "v3", rd.V4: "v4"}          # the name a version's text readings are kept under


def reader(cap: float, version: str = rd.V1) -> rd.Reader:
    return rd.Reader(rd.Cache(OUT / "cache"), rd.Ledger(OUT / "ledger.jsonl", cap=cap), version=version)


def haystack_of(secs: list[rd.Section], extra: str = "") -> rd.Haystack:
    return rd.Haystack("\n\n".join([s.text for s in secs] + ([extra] if extra else [])))


def finish(doc_id: str, variant: str, results: list[dict], hay: rd.Haystack, n_chars: int,
           version: str = rd.V1) -> dict:
    ok = [r for r in sorted(results, key=lambda r: r["part"]) if r.get("answer") is not None]
    merge, check = (rd.merge2, rd.check2) if version in (rd.V2, rd.V3, rd.V4) else (rd.merge, rd.check)
    merged = merge([r["answer"] for r in ok])
    checked = check(merged, hay) if ok else {"kept": {}, "dropped": [], "counts": {}}
    out = {"doc_id": doc_id, "variant": variant, "chars": n_chars, "parts": len(results),
           "failed_parts": [{"part": r["part"], "error": r.get("error"), "finish": r.get("finish_reason")}
                            for r in results if r.get("answer") is None],
           "finish_reasons": [r.get("finish_reason") for r in sorted(results, key=lambda r: r["part"])],
           "usage": {k: sum(r["usage"][k] for r in results) for k in ("prompt", "cached", "output", "thoughts")},
           "usd": round(sum(r["usd"] for r in results), 6), "seconds": round(sum(r["seconds"] for r in results), 2),
           "model_versions": sorted({str(r.get("model_version")) for r in results}),
           "keys": [r["key"] for r in results], "merged": merged, **checked}
    (OUT / "docs").mkdir(parents=True, exist_ok=True)
    (OUT / "docs" / f"{safe(doc_id)}.{variant}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                                                   encoding="utf-8")
    return out


def cmd_run(args) -> None:
    by = rows()
    ids = unsealed(args.only or ([d for d, name, _ in sample() if name == args.set] if args.set else dev_ids()),
                   args.open_test)
    version = VERSIONS[args.version]
    rdr = reader(args.cap, version)
    jobs = []
    plan = {}
    for doc_id in ids:
        secs = rd.sections(by[doc_id], RAW, attached(doc_id))
        ps = rd.parts(doc_id, secs, limit=rd.PROMPTS[version]["part_chars"])
        plan[doc_id] = (secs, ps)
        jobs += [(doc_id, p) for p in ps]
    log(f"{version}: {len(ids)} documents, {len(jobs)} parts; ledger so far {rdr.ledger.total():.4f} USD, "
        f"cap {args.cap}")
    results: dict[str, list[dict]] = defaultdict(list)
    with ThreadPoolExecutor(max_workers=min(4, args.workers)) as pool:
        futs = {pool.submit(rdr.read, p): (doc_id, p) for doc_id, p in jobs}
        for f in as_completed(futs):
            doc_id, p = futs[f]
            try:
                r = f.result()
            except rd.BudgetExceeded as e:
                log(f"  {doc_id} part {p.index}: refused, {e}")
                continue
            except Exception as e:      # noqa: BLE001  one failed call does not stop the others
                log(f"  {doc_id} part {p.index}: {type(e).__name__} {str(e)[:300]}")
                r = {"part": p.index, "answer": None, "error": f"{type(e).__name__}: {str(e)[:300]}", "usage":
                     {"prompt": 0, "cached": 0, "output": 0, "thoughts": 0}, "usd": 0.0, "seconds": 0.0, "key": None}
            results[doc_id].append(r)
            log(f"  {doc_id} part {p.index}/{p.of}: {'cache' if r.get('cached') else 'read'} "
                f"{r.get('usd', 0):.4f} USD {r.get('seconds', 0):.1f} s finish {r.get('finish_reason')}"
                f"{' ERROR ' + str(r.get('error')) if r.get('error') else ''}")
    for doc_id in ids:
        secs, ps = plan[doc_id]
        if len(results[doc_id]) == len(ps):
            o = finish(doc_id, VARIANT[version], results[doc_id], haystack_of(secs), sum(len(s.text) for s in secs),
                       version)
            log(f"{doc_id}: {o['parts']} parts, {o['usd']:.4f} USD, {o['seconds']:.0f} s, dropped {len(o['dropped'])}")
    log(f"ledger total {rdr.ledger.total():.4f} USD")


# ---------------------------------------------------------------- the PDF variant

def pdftotext(pdf: Path) -> str:
    try:
        return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, check=True,
                              timeout=120).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError) as e:
        log(f"pdftotext failed on {pdf}: {e}")
        return ""


def fr_pdf(row: dict) -> Path:
    """The Federal Register's PDF of a document, fetched once into the pilot folder (the archive is not touched)."""
    p = OUT / "pdf" / f"{row['number']}.pdf"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(net.get(row["pdf_url"], accept="application/pdf"))
    return p


def cmd_pdf(args) -> None:
    """A document read from its PDF pages. Federal Register: the header and the FR's PDF (text pages and the images the
    text omits). White House: the post's text, with each attachment given as its PDF instead of its text. The check
    reads the text we hold plus each PDF's text layer: values read only from images cannot be found."""
    unsealed(args.ids, args.open_test)
    by = rows()
    rdr = reader(args.cap)
    variant = f"pdf-p{args.pages}" if args.pages else "pdf"
    for doc_id in args.ids:
        row = by[doc_id]
        if row["source"] in ("federal_register", "public_inspection"):
            pdfs = [fr_pdf(row)]
            say = "[The document is the PDF file given with this text: read all of its pages.]"
            if args.pages:
                first, last = (int(x) for x in args.pages.split("-"))
                pdfs = [page_cut(pdfs[0], first, last)]
                say = (f"[The PDF file given with this text is pages {first} to {last} of the document's Federal "
                       "Register printing, where its annexes are printed as images. Read these pages only, and give "
                       "every code on them.]")
            secs = [rd.Section("document", rd.header(row) + "\n\n" + say)]
            hay_secs = rd.sections(row, RAW)
        elif args.pages:
            log(f"{doc_id}: --pages is for Federal Register printings only: skipped")
            continue
        else:
            files = attached(doc_id)
            pdfs = attachment_pdfs(doc_id)
            secs = rd.sections(row, RAW)[:1]
            secs[0].text += "\n\n" + "\n".join(f"[Attached file {f['name']}: given as a PDF file with this text.]"
                                               for f in files)
            hay_secs = rd.sections(row, RAW, files)
        blob = b"".join(p.read_bytes() for p in pdfs)
        part = rd.Part(doc_id, 1, 1, secs[0].text)
        log(f"{doc_id}: {len(pdfs)} PDF(s), {sum(p.stat().st_size for p in pdfs) // 1024} KB")
        if len(pdfs) != 1:
            log("  one PDF per call in this pilot: skipped")
            continue
        try:
            r = rdr.read(part, pdf=blob, variant=variant)
        except Exception as e:      # noqa: BLE001
            log(f"  {type(e).__name__} {str(e)[:300]}")
            continue
        layer = "\n\n".join(pdftotext(p) for p in pdfs)
        o = finish(doc_id, variant, [r], haystack_of(hay_secs, layer), len(secs[0].text))
        log(f"  {r['usd']:.4f} USD {r['seconds']:.0f} s finish {r.get('finish_reason')}, dropped {len(o['dropped'])}")
    log(f"ledger total {rdr.ledger.total():.4f} USD")


def page_cut(pdf: Path, first: int, last: int) -> Path:
    """Pages first..last of a PDF as their own file beside it (poppler's pdfseparate and pdfunite)."""
    out = pdf.with_name(f"{pdf.stem}.p{first}-{last}.pdf")
    if not out.exists():
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["pdfseparate", "-f", str(first), "-l", str(last), str(pdf), f"{tmp}/p-%d.pdf"], check=True)
            subprocess.run(["pdfunite", *[f"{tmp}/p-{i}.pdf" for i in range(first, last + 1)], str(out)], check=True)
    return out


def attachment_pdfs(doc_id: str) -> list[Path]:
    """The stored PDFs a document links, found through their .meta.json (the archive renames the files)."""
    out = []
    for m in sorted((RAW / "attachments").glob("*.meta.json")):
        if doc_id in (json.loads(m.read_text(encoding="utf-8")).get("linked_from") or []):
            p = m.with_name(m.name[:-len(".meta.json")] + ".pdf")
            if p.exists():
                out.append(p)
    return out


# ---------------------------------------------------------------- the documents as a labeller reads them

def document_text(doc_id: str) -> str:
    """The text a reading is given for a document, whole: the header and body, then each attached file under its
    own line. A labeller reads this file, so the label and the model's reading rest on the same words."""
    secs = rd.sections(rows()[doc_id], RAW, attached(doc_id))
    return "\n\n".join(s.text if s.label == "document" else f"===== {s.label} =====\n{s.text}" for s in secs) + "\n"


def cmd_export(args) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for doc_id in args.only or dev_ids():
        text = document_text(doc_id)
        (out / f"{safe(doc_id)}.txt").write_text(text, encoding="utf-8")
        log(f"{doc_id}: {len(text):,} characters, {text.count(chr(10)):,} lines, sha256 {rd.sha(text)[:16]}")


# ---------------------------------------------------------------- compare

def cut(code: str) -> str:
    """A code as the rules keep it: six digits ('2208.30'), or the four of a heading; chapter 99 keeps eight."""
    d = rd.digits(code)
    if d.startswith("99") and len(d) >= 8:
        return f"{d[:4]}.{d[4:6]}.{d[6:8]}"
    return f"{d[:4]}.{d[4:6]}" if len(d) >= 6 else d[:4]


def rules_body(row: dict) -> str:
    """The body as the rules read it (documents.py: one line of text)."""
    num = row["number"]
    if row["source"] in ("federal_register", "public_inspection"):
        return tx.clean(rd._file(RAW / "fr" / "text" / f"{num}.txt") or rd._file(RAW / "public_inspection" / "text" / f"{num}.txt"))
    if row["source"] == "white_house":
        return documents.wh_body(json.loads(rd._file(RAW / "white_house" / f"{num}.json") or "{}").get("html") or "")
    if row["source"] == "csms":
        return tx.clean(json.loads(rd._file(RAW / "csms" / f"{num}.json") or "{}").get("html") or "")
    return ""


def rules_values(row: dict) -> dict:
    """What the rules read from a document, in the reading's terms (exempt codes: code_lines as goods_of reads them,
    since the rules keep no exempt list)."""
    body = rules_body(row)
    files = [f["text"] for f in attached(row["doc_id"])]
    texts = [t for t in (body, *files) if t]
    read = [x for i, t in enumerate(texts) for x in tx.code_lines(t, annex=i > 0 or not body)]
    exempt = {cut(c) for c, role, _ in read if role == "exempt"}
    dates = set()
    for e in row.get("effective_times") or []:
        dates.add(("effective", e["at"][:10]))
    if row.get("in_transit_until"):
        dates.add(("in_transit_cutoff", row["in_transit_until"][:10]))
    if row.get("expires_at"):
        dates.add(("end", row["expires_at"][:10]))
    counted = set()
    for d in row.get("deadlines") or []:
        k = (DEADLINE_KIND.get(d["kind"], "other"), d["date"])
        (dates if d.get("basis") == "stated" else counted).add(k)
    return {
        "stage": row.get("stage"), "stage_rule": row.get("stage_rule"),
        "basis": set(row.get("instruments") or ([row["instrument"]] if row.get("instrument") else [])),
        "countries": set(row.get("countries") or []), "all_partners": bool(row.get("all_partners")),
        "covered": {cut(c) for c in row.get("hs") or []}, "removed": {cut(c) for c in row.get("hs_removed") or []},
        "exempt": exempt, "ch99": set(row.get("ch99") or []), "rates": {float(x) for x in row.get("rates") or []},
        "dates": dates, "dates_counted": counted, "cites": set(row.get("cites") or []),
    }


def model_values(kept: dict) -> dict:
    goods = defaultdict(set)
    ch99 = set()
    for g in kept.get("goods") or []:
        for c in g.get("codes") or []:
            k = cut(c)
            if rd.digits(c).startswith("99"):
                if len(k) == 10:
                    ch99.add(k)
            else:
                goods[g.get("role") or "covered"].add(k)
    refs, unmapped = set(), []
    for o in kept.get("other_documents") or []:
        keys = tx.citations(o.get("ref") or "")
        refs |= keys
        if not keys:
            unmapped.append(o.get("ref"))
    return {
        "step": (kept.get("step") or {}).get("value"),
        "basis": {BASIS.get(b.get("basis"), "other") for b in kept.get("legal_basis") or []},
        "countries": {str(c.get("country")).upper() for c in kept.get("countries") or [] if c.get("role") == "subject"},
        "countries_exempt": {str(c.get("country")).upper() for c in kept.get("countries") or [] if c.get("role") == "exempt"},
        "all_partners": bool((kept.get("all_partners") or {}).get("value")),
        "covered": goods["covered"], "removed": goods["removed"], "exempt": goods["exempt"], "ch99": ch99,
        "rates": {float(r["rate_percent"]) for r in kept.get("rates") or []},
        "rates_set": {float(r["rate_percent"]) for r in kept.get("rates") or [] if r.get("status") != "mentions"},
        "dates": {(d["kind"], d["date"]) for d in kept.get("dates") or []},
        "cites": refs, "refs_unmapped": unmapped,
    }


def full_text(doc_id: str) -> str:
    """The text the check reads for a document: its sections, as haystack_of joins them."""
    return "\n\n".join(s.text for s in rd.sections(rows()[doc_id], RAW, attached(doc_id)))


def model_values2(kept: dict, text: str) -> dict:
    """reading-v2's values in the comparison's terms: the codes of each list are read from the text between its
    first and last code (rd.list_codes), and take the role the model gave the list."""
    lists = kept.get("goods") or []
    goods = defaultdict(set)
    found = rd.list_codes(lists, text)
    for g, codes in zip(lists, found):
        goods[g.get("role") or "covered"] |= {cut(c) for c in codes}
    return {
        "step": None, "basis": set(), "ch99": set(), "cites": set(), "refs_unmapped": [],
        "countries": {str(c.get("country")).upper() for c in kept.get("countries") or [] if c.get("role") == "subject"},
        "countries_exempt": {str(c.get("country")).upper() for c in kept.get("countries") or [] if c.get("role") == "exempt"},
        "all_partners": bool((kept.get("all_partners") or {}).get("value")),
        "covered": goods["covered"], "removed": goods["removed"], "exempt": goods["exempt"],
        "rates": {float(r["rate_percent"]) for r in kept.get("rates") or [] if r.get("status") != "mentions"},
        "rates_mentioned": {float(r["rate_percent"]) for r in kept.get("rates") or [] if r.get("status") == "mentions"},
        "dates": {(d["kind"], d["date"]) for d in kept.get("dates") or []},
        "lists": [{"role": g.get("role"), "under": g.get("under_heading"), "where": g.get("where"),
                   "said": g.get("count"), "read": len(codes), "ends": bool(g.get("found_first") and g.get("found_last"))}
                  for g, codes in zip(lists, found)],
    }


def cmd_compare(args) -> None:
    by = rows()
    ids = dev_ids()
    strata = {x.split("\t")[0]: x.split("\t")[1] for x in DEV.read_text().splitlines()
              if x.strip() and not x.startswith("#") and "\ttwin-of\t" not in x}
    variant = args.variant
    docs = {}
    for doc_id in ids:
        p = OUT / "docs" / f"{safe(doc_id)}.{variant}.json"
        if p.exists():
            docs[doc_id] = json.loads(p.read_text(encoding="utf-8"))
    log(f"{len(docs)} of {len(ids)} documents have a {variant} reading")
    v2 = variant.startswith("v2")
    fields = (["countries", "covered", "exempt", "removed", "rates", "dates"] if v2 else
              ["countries", "covered", "exempt", "removed", "ch99", "rates", "dates", "cites"])
    tot = {f: Counter() for f in fields}
    step_tab, basis_tab = Counter(), Counter()
    values = []          # one row per value where the two sides differ, for the hand check
    drops = Counter()
    lists = {}
    for doc_id, d in docs.items():
        R = rules_values(by[doc_id])
        M = model_values2(d["kept"], full_text(doc_id)) if v2 else model_values(d["kept"])
        if v2:
            lists[doc_id] = M["lists"]
        else:
            step_tab[(M["step"], R["stage"])] += 1
            basis_tab["agree" if R["basis"] & M["basis"] else "model none" if not M["basis"] else "differ"] += 1
        for x in d["dropped"]:
            drops[x["field"]] += 1
        for f in fields:
            r, m = R[f], (M["rates"] if f == "rates" else M[f])
            t = tot[f]
            t["docs_rules"] += bool(r)
            t["docs_model"] += bool(m)
            t["docs_model_only"] += bool(m and not r)
            t["both"] += len(r & m)
            t["model_only"] += len(m - r)
            t["rules_only"] += len(r - m)
            for v in sorted(m - r, key=str)[:args.per_doc]:
                values.append({"doc_id": doc_id, "stratum": strata.get(doc_id), "field": f, "side": "model only",
                               "value": json.dumps(v) if not isinstance(v, str) else v})
            for v in sorted(r - m, key=str)[:args.per_doc]:
                values.append({"doc_id": doc_id, "stratum": strata.get(doc_id), "field": f, "side": "rules only",
                               "value": json.dumps(v) if not isinstance(v, str) else v})
        if R["all_partners"] != M["all_partners"]:
            values.append({"doc_id": doc_id, "stratum": strata.get(doc_id), "field": "all_partners",
                           "side": f"model {M['all_partners']}, rules {R['all_partners']}", "value": ""})
    given = Counter()
    kept = Counter()
    quoted = Counter()
    for d in docs.values():
        for f, c in d["counts"].items():
            given[f] += c["given"]
            kept[f] += c["kept"]
            quoted[f] += c["quoted"]
    cost = [d["usd"] for d in docs.values()]
    secs = [d["seconds"] for d in docs.values()]
    report = {
        "variant": variant, "documents": len(docs),
        "fields": {f: dict(tot[f]) for f in fields},
        "check": {f: {"given": given[f], "kept": kept[f], "dropped": given[f] - kept[f],
                      "dropped_share": round((given[f] - kept[f]) / given[f], 3) if given[f] else None,
                      "kept_with_quote_found": quoted[f],
                      **{k: sum(d["counts"].get(f, {}).get(k, 0) for d in docs.values())
                         for k in ("marked", "near", "loose", "both_ends") if any(k in d["counts"].get(f, {}) for d in docs.values())}}
                  for f in given},
        "dropped": [{"doc_id": k, **x} for k, d in docs.items() for x in d["dropped"]][:200],
        "lists": {"given": sum(len(v) for v in lists.values()),
                  "ends_found": sum(x["ends"] for v in lists.values() for x in v),
                  "codes_read": sum(x["read"] for v in lists.values() for x in v),
                  "per_document": lists},
        "step_vs_stage": {f"{a} | {b}": n for (a, b), n in sorted(step_tab.items(), key=lambda kv: -kv[1])},
        "step_agrees": sum(n for (a, b), n in step_tab.items() if b in STEP_STAGE.get(a, set())),
        "basis": dict(basis_tab),
        "usd": {"total": round(sum(cost), 4), "mean": round(sum(cost) / len(cost), 4) if cost else None,
                "max": round(max(cost), 4) if cost else None},
        "seconds": {"total": round(sum(secs), 1), "mean": round(sum(secs) / len(secs), 1) if secs else None,
                    "max": round(max(secs), 1) if secs else None},
        "per_document": [{"doc_id": k, "stratum": strata.get(k), "chars": d["chars"], "parts": d["parts"],
                          "usd": d["usd"], "seconds": d["seconds"], "prompt": d["usage"]["prompt"],
                          "output": d["usage"]["output"], "thoughts": d["usage"]["thoughts"],
                          "finish": d["finish_reasons"], "dropped": len(d["dropped"]),
                          "codes_model": (sum(x["read"] for x in lists.get(k, [])) if v2 else
                                          sum(len(g["codes"]) for g in d["kept"].get("goods") or [])),
                          "codes_rules": len(by[k].get("codes") or []), "notes": d["merged"].get("notes")}
                         for k, d in docs.items()],
    }
    (OUT / f"report.{variant}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    with (OUT / f"values.{variant}.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["doc_id", "stratum", "field", "side", "value"])
        w.writeheader()
        w.writerows(values)
    print(json.dumps({k: v for k, v in report.items() if k not in ("per_document", "lists", "dropped")}, indent=1))
    if v2:
        print(json.dumps({k: v for k, v in report["lists"].items() if k != "per_document"}))
    log(f"-> {OUT / f'report.{variant}.json'}, {OUT / f'values.{variant}.csv'} ({len(values)} differing values)")


# ---------------------------------------------------------------- labels beside the readings and the rules

def label_values(label: dict, text: str) -> dict:
    """A label (tests/eval/reading/GUIDELINE.md) in the comparison's terms. A long list is labelled by its first and
    last code, so its codes are read from the text between them, as reading-v2's are."""
    lists = [{**g, "codes": g.get("codes") or []} for g in label.get("goods_lists") or []]
    goods = defaultdict(set)
    for g, codes in zip(lists, rd.list_codes(lists, text)):
        goods[g.get("role") or "covered"] |= {cut(c) for c in codes}
    return {"countries": {str(c.get("country")).upper() for c in label.get("countries") or [] if c.get("role") == "subject"},
            "covered": goods["covered"], "exempt": goods["exempt"], "removed": goods["removed"],
            "rates": {float(r["rate_percent"]) for r in label.get("rates") or [] if float(r["rate_percent"]) != 0},
            "dates": {d["date"] for d in label.get("dates") or []},
            "dated": {(d["kind"], d["date"]) for d in label.get("dates") or []}}


def cmd_labels(args) -> None:
    """Each labelled document: the label's values beside reading-v2's, reading-v1's and the rules'. Rates and dates
    are compared as values of the document (a rate's number, a date's day; `dated` also holds the kind), goods as
    six-digit codes by role. With two labels of a document, the second is compared with the first as well."""
    folder = Path(args.dir)
    if (folder / "manifest.json").exists():
        sys.exit("this folder holds the labels' sample, test documents included: score it with scripts/reading_score.py")
    by = rows()
    fields = ["countries", "covered", "exempt", "removed", "rates", "dates", "dated"]
    tot: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    out = []
    for path in sorted((folder / "out" / "a").glob("*.json")):
        label = json.loads(path.read_text(encoding="utf-8"))
        doc_id = label["doc_id"]
        text = full_text(doc_id)
        L = label_values(label, text)
        sides = {}
        p2 = OUT / "docs" / f"{safe(doc_id)}.v2.json"
        if p2.exists():
            m = model_values2(json.loads(p2.read_text(encoding="utf-8"))["kept"], text)
            sides["v2"] = {**m, "dated": m["dates"], "dates": {d for _, d in m["dates"]}}
        p1 = OUT / "docs" / f"{safe(doc_id)}.text.json"
        if p1.exists():
            m = model_values(json.loads(p1.read_text(encoding="utf-8"))["kept"])
            sides["v1"] = {**m, "rates": m["rates_set"], "dated": m["dates"], "dates": {d for _, d in m["dates"]}}
        R = rules_values(by[doc_id])
        sides["rules"] = {**R, "dated": R["dates"], "dates": {d for _, d in R["dates"]}}
        second = folder / "out" / "b" / path.name
        if second.exists():
            sides["label b"] = label_values(json.loads(second.read_text(encoding="utf-8")), text)
        row = {"doc_id": doc_id, "label": {f: len(L[f]) for f in fields}}
        for name, S in sides.items():
            row[name] = {}
            for f in fields:
                right, extra, missed = len(L[f] & S[f]), len(S[f] - L[f]), len(L[f] - S[f])
                row[name][f] = [right, extra, missed]
                if args.show and (extra or missed) and f in ("rates", "dates", "dated", "countries"):
                    log(f"  {doc_id[:40]} {name} {f}: extra {sorted(S[f] - L[f], key=str)[:8]} missed {sorted(L[f] - S[f], key=str)[:8]}")
                t = tot[name][f]
                t["right"] += right
                t["extra"] += extra
                t["missed"] += missed
        out.append(row)
    summary = {}
    for name, per in tot.items():
        summary[name] = {}
        for f, t in per.items():
            given, there = t["right"] + t["extra"], t["right"] + t["missed"]
            summary[name][f] = {**t, "precision": round(t["right"] / given, 3) if given else None,
                                "recall": round(t["right"] / there, 3) if there else None}
    (OUT / "labels.json").write_text(json.dumps({"documents": out, "summary": summary}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sample")
    r = sub.add_parser("run")
    r.add_argument("--only", nargs="*")
    r.add_argument("--version", choices=sorted(VERSIONS), default="v4")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--cap", type=float, default=CAP)
    r.add_argument("--set", choices=["dev", "test"], help="the documents of the labels' sample in this set")
    r.add_argument("--open-test", action="store_true", help="read test documents: once, for the scoring")
    p = sub.add_parser("pdf")
    p.add_argument("ids", nargs="+")
    p.add_argument("--cap", type=float, default=CAP)
    p.add_argument("--open-test", action="store_true", help="read test documents: once, for the scoring")
    p.add_argument("--pages", help="FIRST-LAST: only these pages of a Federal Register printing, e.g. 9-18")
    e = sub.add_parser("export", help="each document's text as the reader is given it, one file per document")
    e.add_argument("--out", required=True)
    e.add_argument("--only", nargs="*")
    c = sub.add_parser("compare")
    c.add_argument("--variant", default="text")
    c.add_argument("--per-doc", type=int, default=6)
    lb = sub.add_parser("labels", help="labels beside the readings and the rules")
    lb.add_argument("--dir", required=True, help="the labelling folder: out/a/*.json, and out/b/ for second labels")
    lb.add_argument("--show", action="store_true", help="print the rates, dates and countries that differ")
    a = ap.parse_args()
    {"sample": cmd_sample, "run": cmd_run, "pdf": cmd_pdf, "export": cmd_export, "compare": cmd_compare,
     "labels": cmd_labels}[a.cmd](a)


if __name__ == "__main__":
    main()
