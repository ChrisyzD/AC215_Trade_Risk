"""The labels of docs/official-verification/PLAN_READING.md: the sample, and what a labelling run checks itself with.

    uv run python scripts/reading_labels.py draw --out DIR    # the sample -> tests/eval/reading/sample.tsv; DIR filled
    uv run python scripts/reading_labels.py check --dir DIR   # every label against the guideline's format and its text
    uv run python scripts/reading_labels.py agree --dir DIR   # test documents whose two labels differ
    uv run python scripts/reading_labels.py final --dir DIR   # one label per document -> DIR/final/
    uv run python scripts/reading_labels.py usage --dir DIR   # tokens and time of the labelling subagents

DIR is the labelling folder, outside git (data/reading_labels/v1):

    GUIDELINE.md, BRIEFS.md      copies of tests/eval/reading/'s, as the round used them
    manifest.json                the sample: doc_id, file, set (dev or test), stratum, sha256 of the text
    docs/<id>.txt                each document as a labeller reads it (the text a reading is given)
    out/a/<id>.json              the first label of every document
    out/b/<id>.json              the second label of every test document
    out/c/<id>.json              the third reading of a test document whose two labels differ: it settles them
    disagreements.json, final/, usage.json     written by agree, final and usage

Only `draw` reads the official archive (and only reads it). The other commands need DIR alone.

The sample: 200 documents, one per act (a White House post and its Federal Register printing are one act, and only one
of them is drawn). 120 for development, the pilot's 42 among them, and 80 for the test, which the reader and whoever
builds it do not read until the one scoring. Drawn by stratum (legal basis; Commerce and the USITC apart for
antidumping and countervailing duty), at fixed numbers a stratum, so that the rare kinds are present; inside a stratum
every kind (the step for antidumping, the source for the others) gets one or two documents first and the rest are
drawn at random. The plan asked for every document behind a "needs review" reason: there are 204, more than the
sample, so the strata where 35 of the 38 such measures sit are drawn heavily instead, and the sample says which of
its documents are behind one.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

from trade_risk_registry.official import reading as rd

HERE = Path(__file__).resolve().parent.parent          # src/measure-registry
REPO = HERE.parent.parent
EVAL = HERE / "tests" / "eval" / "reading"
SAMPLE = EVAL / "sample.tsv"
GUIDELINE = "v1"

SEED = "reading-labels-2026-12-09"
MIN_CHARS = 200
# stratum: (test, new development documents). The pilot's 42 development documents are added to the second.
QUOTA = {"ieepa": (12, 11), "s232": (10, 9), "s301": (10, 9), "s338": (5, 4), "s201": (4, 3),
         "export_control": (5, 6), "other": (4, 4), "adcvd-itc": (8, 8), "adcvd-ita": (22, 24)}
SPARE = "adcvd-ita"                                     # takes what a small stratum cannot fill; drawn last

ROLES = {"covered", "exempt", "removed"}
STATUS = {"sets", "proposes", "conditional"}
KINDS = {"country", "product", "company", "all", "other"}
FIELDS = ["all_partners", "subject", "exempt_countries", "covered", "exempt", "removed", "rates", "dates"]
# USD per million tokens, Opus 5.5: input, cache write (5 minutes), cache read, output
PRICE = {"input_tokens": 4.0, "cache_creation_input_tokens": 5.0, "cache_read_input_tokens": 0.2, "output_tokens": 20.0}


def log(*a) -> None:
    print(*a, file=sys.stderr, flush=True)


def safe(doc_id: str) -> str:
    return doc_id.replace(":", "_").replace("/", "_")


# ---------------------------------------------------------------- draw

def stratum(row: dict) -> str:
    ins = row.get("instrument")
    if ins == "adcvd":
        return "adcvd-itc" if row.get("agency") == "itc" else "adcvd-ita"
    return "other" if ins in ("other", "s122") else ins


def kind(row: dict) -> str:
    """What is kept present inside a stratum: the step for antidumping documents, the source for the others."""
    return (row.get("stage") or "none") if row.get("instrument") == "adcvd" else row["source"]


def pick(groups: dict[str, list[str]], quota: int, rng: random.Random) -> list[str]:
    """`quota` keys from `groups`: one from every group first (two when the quota is 8 or more), the smallest group
    first, then the rest at random from all that is left."""
    floor = 2 if quota >= 8 else 1
    left = {g: sorted(xs) for g, xs in groups.items()}
    for g in sorted(left):
        rng.shuffle(left[g])
    out: list[str] = []
    for g in sorted(left, key=lambda g: (len(left[g]), g)):
        for _ in range(min(floor, len(left[g]), quota - len(out))):
            out.append(left[g].pop())
    rest = sorted(x for xs in left.values() for x in xs)
    rng.shuffle(rest)
    return out + rest[:max(0, quota - len(out))]


def cmd_draw(args) -> None:
    import reading_pilot as rp                          # the archive's rows and the text a reading is given

    out = Path(args.out).resolve()
    if SAMPLE.exists() and not args.again:
        sys.exit(f"{SAMPLE} exists: the sample is drawn once. --again only rewrites the same draw.")
    by = rp.rows()
    pilot = rp.dev_ids()
    barred = {x.split("\t")[0] for x in rp.DEV.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")}
    measures = json.loads((rp.RAW.parent / "measures.json").read_text(encoding="utf-8"))
    measures = measures if isinstance(measures, list) else measures["measures"]
    review = {d for m in measures if m.get("needs_review") for d in m.get("doc_ids") or []}

    def readable(r: dict) -> bool:
        return bool(r.get("instrument")) and r["source"] != "usitc" and (r.get("text_chars") or 0) >= MIN_CHARS

    seen: set[str] = set()
    pools: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    twins: dict[str, list[str]] = {}
    for doc_id in sorted(by):
        if doc_id in seen:
            continue
        act, stack = {doc_id}, [doc_id]
        while stack:
            for t in (by.get(stack.pop()) or {}).get("same_as") or []:
                if t in by and t not in act:
                    act.add(t)
                    stack.append(t)
        seen |= act
        can = sorted(x for x in act if readable(by[x]))
        if not can or act & barred:
            continue
        one = random.Random(f"{SEED}:act:{min(act)}").choice(can)
        twins[one] = sorted(act - {one})
        pools[stratum(by[one])][kind(by[one])].append(one)

    sizes = {(s, k): len(xs) for s, g in pools.items() for k, xs in g.items()}
    chosen: dict[str, str] = {}
    short = [0, 0]
    for s in QUOTA:
        for i, name in enumerate(("test", "dev")):
            want = QUOTA[s][i] + (short[i] if s == SPARE else 0)
            groups = {k: [x for x in xs if x not in chosen] for k, xs in pools[s].items()}
            got = pick(groups, want, random.Random(f"{SEED}:{s}:{name}"))
            if s != SPARE:
                short[i] += want - len(got)
            for x in got:
                chosen[x] = name
            log(f"{s:<15} {name:<4} wanted {want:>2} drew {len(got):>2} of {sum(len(v) for v in groups.values())}")

    rows = []
    for doc_id in pilot:
        rows.append((doc_id, "dev", "pilot", sorted(by[doc_id].get("same_as") or [])))
    for doc_id, name in chosen.items():
        rows.append((doc_id, name, "draw", twins[doc_id]))
    assert not {d for d, s, *_ in rows if s == "test"} & barred
    assert len({d for d, *_ in rows}) == len(rows)

    (out / "docs").mkdir(parents=True, exist_ok=True)
    manifest, lines = [], [
        "# The sample of PLAN_READING.md's labels, drawn once (scripts/reading_labels.py draw, seed in the script).",
        "# A test document is not read by the reader or by whoever builds it until the one scoring; neither is a twin",
        "# (the same act's other printing). sha256 is of the text a labeller and a reading are given.",
        "# doc_id\tset\tdrawn\tstratum\tkind\tkind_size\treview\tchars\tsha256\ttwins"]
    for doc_id, name, how, tw in sorted(rows, key=lambda x: (x[1], stratum(by[x[0]]), x[0])):
        r = by[doc_id]
        text = rp.document_text(doc_id)
        (out / "docs" / f"{safe(doc_id)}.txt").write_text(text, encoding="utf-8")
        row = {"doc_id": doc_id, "file": f"docs/{safe(doc_id)}.txt", "set": name, "drawn": how, "stratum": stratum(r),
               "kind": kind(r), "kind_size": sizes.get((stratum(r), kind(r))), "review": doc_id in review,
               "chars": len(text), "sha256": rd.sha(text), "twins": tw}
        manifest.append(row)
        lines.append("\t".join(str(row[k]) if k != "twins" else ",".join(tw) for k in
                               ("doc_id", "set", "drawn", "stratum", "kind", "kind_size", "review", "chars", "sha256", "twins")))
    SAMPLE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    for name in ("GUIDELINE.md", "BRIEFS.md"):
        shutil.copyfile(EVAL / name, out / name)
    for sub in ("a", "b", "c"):
        (out / "out" / sub).mkdir(parents=True, exist_ok=True)
    by_set = Counter(m["set"] for m in manifest)
    log(f"{len(manifest)} documents ({dict(by_set)}), {sum(m['review'] for m in manifest)} behind a review reason, "
        f"{sum(m['chars'] for m in manifest):,} characters -> {out}; the sample -> {SAMPLE}")
    for name in ("dev", "test"):
        log(f"  {name}: " + ", ".join(f"{s} {n}" for s, n in sorted(Counter(m['stratum'] for m in manifest if m['set'] == name).items())))


# ---------------------------------------------------------------- the folder

def manifest_of(folder: Path) -> dict[str, dict]:
    return {m["doc_id"]: m for m in json.loads((folder / "manifest.json").read_text(encoding="utf-8"))}


def text_of(folder: Path, m: dict) -> str:
    text = (folder / m["file"]).read_text(encoding="utf-8")
    if rd.sha(text) != m["sha256"]:
        sys.exit(f"{m['file']} is not the text the sample froze")
    return text


def load(path: Path) -> dict | None:
    try:
        v = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return v if isinstance(v, dict) else None


# ---------------------------------------------------------------- check

def _quoted(quote, flat: str) -> bool:
    return bool(quote) and (rd.quote_span(quote, flat, gap=2000) is not None or rd.quote_scattered(quote, flat) is not None)


def problems(label: dict | None, m: dict, text: str, guideline: str = GUIDELINE) -> tuple[list[str], list[str]]:
    """(errors, warnings) of one label. An error means the label cannot be scored as it is and is made again; a
    warning is for a person to look at."""
    if label is None:
        return ["not a JSON object"], []
    err, warn = [], []
    flat = rd.Haystack(text).flat
    if label.get("doc_id") != m["doc_id"]:
        err.append(f"doc_id is {label.get('doc_id')!r}, not {m['doc_id']!r}")
    if label.get("guideline") != guideline:
        err.append(f"guideline is {label.get('guideline')!r}, not {guideline!r}")
    for k in ("countries", "goods_lists", "rates", "dates", "unsure"):
        if not isinstance(label.get(k), list):
            err.append(f"{k} is not a list")
    if not isinstance((label.get("all_partners") or {}).get("value"), bool):
        err.append("all_partners.value is not true or false")
    if err:
        return err, warn
    if label["all_partners"]["value"] and not _quoted(label["all_partners"].get("quote"), flat):
        warn.append("all_partners: quote not found")

    for c in label["countries"]:
        code = str(c.get("country") or "")
        if not re.fullmatch(r"[A-Z]{2}", code) or code == "US":
            err.append(f"country {code!r} is not a two-letter code of a country other than the United States")
        if c.get("role") not in ("subject", "exempt"):
            err.append(f"country {code}: role {c.get('role')!r}")
        if not _quoted(c.get("quote"), flat):
            warn.append(f"country {code}: quote not found")

    for g, codes in zip(label["goods_lists"], rd.list_codes(label["goods_lists"], text)):
        name = f"list {g.get('where') or g.get('first_code')!r}"
        if g.get("role") not in ROLES:
            err.append(f"{name}: role {g.get('role')!r}")
        for end in ("first_code", "last_code"):
            d = rd.digits(str(g.get(end) or ""))
            if not 4 <= len(d) <= 10 or d.startswith("99"):
                err.append(f"{name}: {end} {g.get(end)!r} is not a code of 4 to 10 digits outside chapter 99")
            elif not rd.code_found(str(g[end]), text):
                err.append(f"{name}: {end} {g[end]} is not in the document")
        n, own = g.get("count"), g.get("codes") or []
        if not isinstance(n, int) or n < 1:
            err.append(f"{name}: count {n!r}")
        elif n <= 40 and len(own) != n:
            err.append(f"{name}: {n} codes counted and {len(own)} written out")
        elif n > 40 and own:
            warn.append(f"{name}: over 40 codes and {len(own)} written out")
        elif n > 40 and codes and abs(len(codes) - n) > max(3, 0.1 * n):
            warn.append(f"{name}: count {n}, and {len(codes)} codes stand between its first and last code")
        if not codes:
            err.append(f"{name}: no code can be read between its first and last code")
        for c in own:
            if not rd.code_found(str(c), text):
                err.append(f"{name}: code {c} is not in the document")
        if not _quoted(g.get("what"), flat):
            warn.append(f"{name}: quote not found")

    for r in label["rates"]:
        v = r.get("rate_percent")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            err.append(f"rate {v!r} is not a number of zero or more")
            continue
        if r.get("status") not in STATUS:
            err.append(f"rate {v}: status {r.get('status')!r}")
        if r.get("applies_to_kind") not in KINDS:
            err.append(f"rate {v}: applies_to_kind {r.get('applies_to_kind')!r}")
        if not r.get("quote"):
            err.append(f"rate {v}: no quote")
        elif not _quoted(r["quote"], flat):
            warn.append(f"rate {v}: quote not found")
        elif v and not rd.rate_in_quote(float(v), r["quote"])[0]:
            warn.append(f"rate {v}: the number is not in its quote")

    for d in label["dates"]:
        try:
            iso = date.fromisoformat(str(d.get("date")))
        except ValueError:
            err.append(f"date {d.get('date')!r} is not YYYY-MM-DD")
            continue
        if d.get("kind") not in rd.DATE_KINDS:
            err.append(f"date {iso}: kind {d.get('kind')!r}")
        if not d.get("quote"):
            err.append(f"date {iso}: no quote")
        elif not _quoted(d["quote"], flat):
            warn.append(f"date {iso}: quote not found")
        if iso.isoformat() not in rd.dates_in(text):
            warn.append(f"date {iso}: not written in the document in a form the check reads")
    return err, warn


def cmd_check(args) -> None:
    folder = Path(args.dir).resolve()
    man = manifest_of(folder)
    by_file = {Path(m["file"]).stem: m for m in man.values()}
    bad = n = 0
    warned = Counter()
    for sub in ("a", "b", "c"):
        for path in sorted((folder / "out" / sub).glob("*.json")):
            n += 1
            m = by_file.get(path.stem)
            if m is None:
                err, warn = [f"no document of the sample is named {path.stem}"], []
            elif sub in ("b", "c") and m["set"] != "test":
                err, warn = ["a second or third label of a development document"], []
            else:
                err, warn = problems(load(path), m, text_of(folder, m))
            bad += bool(err)
            warned[sub] += len(warn)
            for e in err:
                print(f"ERROR  out/{sub}/{path.name}: {e}")
            if args.warnings:
                for w in warn:
                    print(f"warn   out/{sub}/{path.name}: {w}")
    have = {sub: {p.stem for p in (folder / "out" / sub).glob("*.json")} for sub in ("a", "b", "c")}
    missing_a = sorted(m["doc_id"] for m in man.values() if Path(m["file"]).stem not in have["a"])
    missing_b = sorted(m["doc_id"] for m in man.values() if m["set"] == "test" and Path(m["file"]).stem not in have["b"])
    print(json.dumps({"labels": n, "with_errors": bad, "warnings": dict(warned), "first_label_missing": len(missing_a),
                      "second_label_missing": len(missing_b), "missing_first": missing_a[:400],
                      "missing_second": missing_b[:400]}, indent=1))
    sys.exit(1 if bad else 0)


# ---------------------------------------------------------------- agree

def cut(code: str) -> str:
    d = rd.digits(code)
    return f"{d[:4]}.{d[4:6]}" if len(d) >= 6 else d[:4]


def values(label: dict, text: str) -> dict[str, set]:
    """A label as the sets it is scored on: countries by role, six-digit codes by the role of their list (a long
    list's codes are read from the text between its first and last code), rates as numbers, dates with their kind."""
    lists = [{**g, "codes": g.get("codes") or []} for g in label.get("goods_lists") or []]
    goods: dict[str, set] = defaultdict(set)
    for g, codes in zip(lists, rd.list_codes(lists, text)):
        goods[g.get("role")] |= {cut(c) for c in codes}
    cs = label.get("countries") or []
    return {"all_partners": {bool((label.get("all_partners") or {}).get("value"))},
            "subject": {c["country"] for c in cs if c.get("role") == "subject"},
            "exempt_countries": {c["country"] for c in cs if c.get("role") == "exempt"},
            "covered": goods["covered"], "exempt": goods["exempt"], "removed": goods["removed"],
            "rates": {float(r["rate_percent"]) for r in label.get("rates") or []},
            "dates": {f"{d['kind']} {d['date']}" for d in label.get("dates") or []}}


def differences(a: dict, b: dict, text: str) -> dict[str, dict]:
    """Field -> what only the first label has and what only the second has; empty when the two labels are scored
    alike. A long difference of codes is given as a count and its first few."""
    A, B = values(a, text), values(b, text)
    out = {}
    for f in FIELDS:
        if A[f] != B[f]:
            only = {"only_a": sorted(A[f] - B[f], key=str), "only_b": sorted(B[f] - A[f], key=str)}
            out[f] = {k: (v if len(v) <= 12 else {"count": len(v), "first": v[:6]}) for k, v in only.items()}
    return out


def pairs(folder: Path):
    for m in manifest_of(folder).values():
        if m["set"] != "test":
            continue
        a, b = (load(folder / "out" / s / f"{Path(m['file']).stem}.json") for s in ("a", "b"))
        yield m, a, b


def cmd_agree(args) -> None:
    folder = Path(args.dir).resolve()
    out, both, fields = {}, 0, Counter()
    for m, a, b in pairs(folder):
        if a is None or b is None:
            continue
        both += 1
        diff = differences(a, b, text_of(folder, m))
        if diff:
            fields.update(diff.keys())
            out[m["doc_id"]] = {"file": Path(m["file"]).stem, "differences": diff,
                                "lists_a": [[g.get("role"), g.get("where"), g.get("first_code"), g.get("last_code")]
                                            for g in a.get("goods_lists") or []],
                                "lists_b": [[g.get("role"), g.get("where"), g.get("first_code"), g.get("last_code")]
                                            for g in b.get("goods_lists") or []]}
    (folder / "disagreements.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({"test_documents_with_two_labels": both, "agree": both - len(out), "differ": len(out),
                      "differ_by_field": dict(fields), "third_reading_needed": sorted(out)}, indent=1))


# ---------------------------------------------------------------- final

def cmd_final(args) -> None:
    folder = Path(args.dir).resolve()
    man = manifest_of(folder)
    dest = folder / "final"
    dest.mkdir(exist_ok=True)
    done, waiting = Counter(), []
    for m in man.values():
        stem = Path(m["file"]).stem
        a, b, c = (load(folder / "out" / s / f"{stem}.json") for s in ("a", "b", "c"))
        if m["set"] == "dev":
            label, how = a, "one reading"
        elif a is None or b is None:
            label, how = None, ""
        elif not differences(a, b, text_of(folder, m)):
            label, how = a, "two readings agree"
        else:
            label, how = c, "settled by a third reading"
        if label is None or problems(label, m, text_of(folder, m))[0]:
            waiting.append(m["doc_id"])
            continue
        (dest / f"{stem}.json").write_text(json.dumps({**label, "set": m["set"], "label_by": how}, indent=1), encoding="utf-8")
        done[f"{m['set']}: {how}"] += 1
    print(json.dumps({"final_labels": sum(done.values()), "by": dict(done), "waiting": sorted(waiting)}, indent=1))


# ---------------------------------------------------------------- usage

def reading_of(brief: str, want: re.Pattern) -> tuple[str, str]:
    """Which label a brief asks for: a third reading's brief names the two labels it settles before its own."""
    hits = want.findall(brief)
    return next((h for h in hits if h[0] == "c"), hits[0])


def cmd_usage(args) -> None:
    """Tokens and time of every subagent whose brief names an output path under DIR/out: read from Claude Code's
    transcripts of this project, whichever session started them."""
    folder = Path(args.dir).resolve()
    root = Path(args.transcripts) if args.transcripts else \
        Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(REPO))
    want = re.compile(re.escape(str(folder / "out")) + r"/([abc])/([^\s\"'`]+?)\.json")
    rows = []
    for path in sorted(root.glob("*/subagents/agent-*.jsonl")):
        brief, seen, stamps = None, {}, []
        for line in path.open(encoding="utf-8", errors="replace"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            msg = o.get("message") if isinstance(o.get("message"), dict) else {}
            if brief is None and o.get("type") == "user":
                c = msg.get("content")
                brief = c if isinstance(c, str) else json.dumps(c)
                if not want.search(brief or ""):
                    break
            if o.get("timestamp"):
                stamps.append(o["timestamp"])
            if o.get("type") == "assistant" and msg.get("usage"):
                seen[msg.get("id")] = (msg["usage"], msg.get("model"))
        if not seen:
            continue
        reading, file = reading_of(brief or "", want)
        tok = {k: sum((u.get(k) or 0) for u, _ in seen.values()) for k in PRICE}
        secs = (datetime.fromisoformat(stamps[-1].replace("Z", "+00:00"))
                - datetime.fromisoformat(stamps[0].replace("Z", "+00:00"))).total_seconds() if len(stamps) > 1 else 0.0
        rows.append({"reading": reading, "file": file, "agent": path.stem, "session": path.parent.parent.name,
                     "models": sorted({m for _, m in seen.values() if m}), "turns": len(seen), **tok,
                     "seconds": round(secs, 1), "usd": round(sum(tok[k] * PRICE[k] for k in PRICE) / 1e6, 4)})
    total = {k: sum(r[k] for r in rows) for k in (*PRICE, "turns", "seconds", "usd")}
    by = {s: {"readings": sum(r["reading"] == s for r in rows), "usd": round(sum(r["usd"] for r in rows if r["reading"] == s), 2)}
          for s in "abc"}
    (folder / "usage.json").write_text(json.dumps({"total": total, "by_reading": by, "readings": rows}, indent=1), encoding="utf-8")
    print(json.dumps({"subagents": len(rows), "by_reading": by, "total": {**total, "usd": round(total["usd"], 2)},
                      "models": sorted({m for r in rows for m in r["models"]}),
                      "note": "usd is what these tokens cost through the API (Opus 5.5, 5-minute cache writes)"}, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("draw")
    d.add_argument("--out", required=True, help="the labelling folder to fill")
    d.add_argument("--again", action="store_true", help="write the same draw again (the seed is fixed)")
    c = sub.add_parser("check")
    c.add_argument("--dir", required=True)
    c.add_argument("--warnings", action="store_true", help="print each warning, not only their number")
    for name in ("agree", "final"):
        sub.add_parser(name).add_argument("--dir", required=True)
    u = sub.add_parser("usage")
    u.add_argument("--dir", required=True)
    u.add_argument("--transcripts", help="Claude Code's folder of this project's sessions (default: found from the repo's path)")
    args = ap.parse_args()
    {"draw": cmd_draw, "check": cmd_check, "agree": cmd_agree, "final": cmd_final, "usage": cmd_usage}[args.cmd](args)


if __name__ == "__main__":
    main()
