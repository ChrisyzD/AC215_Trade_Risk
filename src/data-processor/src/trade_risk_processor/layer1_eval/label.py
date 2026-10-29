"""Relevance labels for layer 1: a blind labeller reads each sampled title and labels it per GUIDELINES_v2_scope.md.

Jev is no longer the reference; on the tune weeks it only sets the strata. Per tune week, 8 strata = {coarse-hit,
coarse-miss} x Jev score {<0.1, 0.1-0.3, 0.3-0.55, >=0.55}, all within the frozen design rows (which already carry a
Jev answer). In the code and the frozen files the two regions keep their first names, "coarse" and "dropped".
Allocation per week (ALLOC_V4), two weeks 26,391 titles:

  coarse-miss, Jev >= 0.55      all   of 1,245 design rows: the stratum where the current rule loses most relevant
                                      stories, so it is labelled in full (label pi = 1)
  coarse-miss, Jev 0.3-0.55     450   of 3,306: Neyman, n_h ~ N_h * sqrt(p(1-p)) with a guessed relevant rate of 0.05
  coarse-miss, Jev 0.1-0.3     3000   of ~11,000 design rows (~92,000 articles)
  coarse-miss, Jev < 0.1       5000   of ~24,400 design rows (~202,000 articles): the safety net for stories both Jev
                                      and the rules miss
  coarse-hit, Jev >= 0.55       500   of ~13,600; these rows are all in the design, but are only sampled for labels
  coarse-hit, each other bin   1000   of 11,000-22,000; they bound what a method loses when it rejects coarse-hit rows

Each stratum grew in steps: v1 (ALLOC) had 300 / 450 / 250 / 250 in coarse-miss and 120 in each coarse-hit bin, v2
(ALLOC_V2) 1,000 in coarse-miss Jev < 0.1, v3 3,000 and 5,000 in coarse-miss Jev 0.1-0.3 and < 0.1, v4 the numbers
above. Each step draws only from rows the one before did not take, so every stratum is still one simple random sample,
and every step was taken before any new method was designed. Final weight = 1 / (design pi x label pi), label pi =
n_h / design rows in stratum h.

Labelling runs in batches of ~50 in clean contexts (Claude Code subagents): each sees guideline.md, instructions.md and
a file of random ids + titles, nothing else (no source, URL, Jev answer, rule, stratum or project background), judges
every title itself and writes one JSON line per title. In each labelling round 100 titles go again into separate
batches under new ids, to measure how consistent the labeller is.
"""

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_processor.jev_lab.cli import GOLD_DIR
from trade_risk_processor.layer1_eval import frame

BINS = [(-np.inf, 0.1, "<0.1"), (0.1, 0.3, "0.1-0.3"), (0.3, 0.55, "0.3-0.55"), (0.55, np.inf, ">=0.55")]
ALLOC = {("coarse", b): 120 for _, _, b in BINS} | {
    ("dropped", ">=0.55"): 300, ("dropped", "0.3-0.55"): 450, ("dropped", "0.1-0.3"): 250, ("dropped", "<0.1"): 250}
ALLOC_V2 = ALLOC | {("dropped", "<0.1"): 1000}
ALLOC_V3 = ALLOC_V2 | {("dropped", "0.1-0.3"): 3000, ("dropped", "<0.1"): 5000}
ALL = None                                      # label every design row of the stratum
ALLOC_V4 = ALLOC_V3 | {("coarse", b): 1000 for _, _, b in BINS[:3]} | {("coarse", ">=0.55"): 500,
                                                                      ("dropped", ">=0.55"): ALL}
ALLOCS = {1: ALLOC, 2: ALLOC_V2, 3: ALLOC_V3, 4: ALLOC_V4}
PILOT = 50
BATCH = 50
N_REPEAT = 100

LABELS = ("relevant", "borderline", "none")
FIELDS = {"label": LABELS, "category": ("policy", "disruption", "none"),
          "borderline_type": ("fuel_price_no_event", "summit_visit_investment_no_measure", "other", "none"),
          "headline_usable": (True, False), "confidence": ("high", "medium", "low"), "note": None}

INSTRUCTIONS = """# Task

Label each news headline in your input file using the guideline in guideline.md.

Judge every headline yourself, one at a time, from the headline text alone. Do not write or run code, and do not use
keyword lists or any other mechanical rule: read each headline and decide. Do not look anything up, and do not open any
file other than guideline.md, this file and your input file.

For each headline give:

- label: "relevant", "borderline" or "none".
  - relevant: the guideline's trade_relevant is clearly true (category policy or disruption).
  - borderline: always use borderline for these two kinds of headline, even when they lean relevant:
    (a) oil, fuel or gas price news with no specific supply event named (a price move, outlook or forecast, or prices
        "rising on war fears" with no named attack, closure, outage or measure);
    (b) a summit, state visit, leaders' call or investment announcement with no specific trade measure named.
    Also use borderline when a headline is genuinely ambiguous under the guideline and you cannot decide.
  - none: the guideline's category none.
- category: for relevant or borderline, the category it would have if counted ("policy" or "disruption"); "none" when
  the label is none.
- borderline_type: "fuel_price_no_event" or "summit_visit_investment_no_measure" for cases (a) and (b), "other" for any
  other borderline, "none" when the label is not borderline.
- headline_usable: false if the text is not a real headline (tags, page ids, a site name, a photo caption) or you
  cannot read it; label such text none unless it still clearly shows a relevant story. Non-English headlines are usable
  if you can read them.
- confidence: "high", "medium" or "low", about the label.
- note: one short English sentence giving your reason.

Ignore the guideline's Fields other than trade_relevant and category, and its Output section; answer only in the format
below.

# Output

One JSON object per line, one line per input headline, in the input order, with exactly these keys:

{"id": "...", "label": "...", "category": "...", "borderline_type": "...", "headline_usable": true, "confidence": "...", "note": "..."}

Write all lines to your output file with a single Write call.
"""


def _size(alloc: dict, key: tuple, rows: int) -> int:
    return rows if alloc[key] is ALL else min(alloc[key], rows)


def bin_of(score: pd.Series) -> pd.Series:
    out = pd.Series(index=score.index, dtype=object)
    for lo, hi, name in BINS:
        out[(score >= lo) & (score < hi)] = name
    return out.astype(str)


COLS = ["label_id", "week", "row_id", "region", "bin", "lstratum", "pi", "label_pi", "n_h", "design_rows_h",
        "final_weight", "score", "pilot"]


def draw(D: pd.DataFrame, seed: int, alloc: dict = ALLOC) -> tuple[pd.DataFrame, dict]:
    """D: design rows with week, row_id, stratum, pi, score. One row per sampled title (v1; later versions extend)."""
    D = D.assign(region=D["stratum"], bin=bin_of(D["score"]))
    rng = np.random.default_rng(seed)
    parts, sizes = [], {}
    for (week, region, b), g in D.groupby(["week", "region", "bin"], sort=True):
        n = _size(alloc, (region, b), len(g))
        s = g.iloc[np.sort(rng.choice(len(g), size=n, replace=False))].copy()
        s["label_pi"] = n / len(g)
        s["n_h"], s["design_rows_h"] = n, len(g)
        sizes[f"{week}|{region}|{b}"] = {"design_rows": len(g), "sampled": n}
        parts.append(s)
    S = pd.concat(parts, ignore_index=True)
    S["lstratum"] = S["region"] + "|" + S["bin"]
    S["final_weight"] = 1.0 / (S["pi"] * S["label_pi"])
    S = S.iloc[rng.permutation(len(S))].reset_index(drop=True)          # labelling order says nothing about strata
    S["label_id"] = [f"L{i:05d}" for i in range(1, len(S) + 1)]
    order = S.groupby(["week", "lstratum"]).cumcount()                 # pilot: round-robin over the 16 strata
    S["pilot"] = False
    S.loc[S.assign(o=order).sort_values(["o", "label_id"]).index[:PILOT], "pilot"] = True
    return S[COLS], {"kind": "label_sample", "rows": len(S), "seed": seed, "alloc": {f"{r}|{b}": n for (r, b), n in
                                                                                     alloc.items()}, "strata": sizes}


def extend(S: pd.DataFrame, D: pd.DataFrame, seed: int, version: int) -> tuple[pd.DataFrame, dict]:
    """Top every stratum of label sample S up to ALLOCS[version] with rows S did not take; label pi and weights follow
    the new size. The new titles get the next label ids."""
    alloc = ALLOCS[version]
    D = D.assign(region=D["stratum"], bin=bin_of(D["score"]))
    rng = np.random.default_rng(seed)
    S, add, sizes = S.copy(), [], {}
    for (week, region, b), g in D.groupby(["week", "region", "bin"], sort=True):
        have = S[(S["week"] == week) & (S["region"] == region) & (S["bin"] == b)]
        n = _size(alloc, (region, b), len(g))
        rest = g[~g["row_id"].isin(have["row_id"])]
        extra = rest.iloc[np.sort(rng.choice(len(rest), size=n - len(have), replace=False))].copy()
        add.append(extra)
        sizes[f"{week}|{region}|{b}"] = {"design_rows": len(g), "sampled": n, "added": len(extra)}
    A = pd.concat(add, ignore_index=True)
    A["lstratum"], A["pilot"] = A["region"] + "|" + A["bin"], False
    A = A.iloc[rng.permutation(len(A))].reset_index(drop=True)
    A["label_id"] = [f"L{i:05d}" for i in range(len(S) + 1, len(S) + len(A) + 1)]
    S = pd.concat([S, A], ignore_index=True)
    for (week, region, b), idx in S.groupby(["week", "region", "bin"]).groups.items():
        n, N = len(idx), sizes[f"{week}|{region}|{b}"]["design_rows"]
        S.loc[idx, ["n_h", "design_rows_h", "label_pi"]] = [n, N, n / N]
    S["final_weight"] = 1.0 / (S["pi"] * S["label_pi"])
    return S[COLS], {"kind": "label_sample", "version": version, "rows": len(S), "added": len(A), "seed_extend": seed,
                     "alloc": {f"{r}|{b}": n for (r, b), n in alloc.items()}, "strata": sizes,
                     "built_from": f"label sample v{version - 1}, extended"}


def titles(S: pd.DataFrame) -> pd.Series:
    """Title of each sampled row, by label_id."""
    out = {}
    for w, g in S.groupby("week"):
        f = frame.load(w, ["title"])
        out.update(zip(g["label_id"], f.loc[g["row_id"], "title"]))
    return pd.Series(out)


def make_batches(S: pd.DataFrame, workdir: Path, seed: int, tag: str = "", batch: int = BATCH) -> pd.DataFrame:
    """Blind batch files in workdir: guideline.md, instructions.md, in/<batch>.json (random ids + titles only).

    Returns the private map: blind id -> label_id, batch, repeat flag. Main batches <tag>m001.. hold every title of S
    once; repeat batches <tag>r001.. hold N_REPEAT of them again under new ids. The tag keeps batch names unique across
    labelling rounds.
    """
    rng = np.random.default_rng(seed)
    t = titles(S)
    n_rep = min(N_REPEAT, len(S))
    ids = iter(_blind_ids(len(S) + n_rep, rng))
    order = S["label_id"].to_numpy()[rng.permutation(len(S))]
    rows = []
    for i, chunk in enumerate(np.array_split(order, int(np.ceil(len(order) / batch))), 1):
        rows += [{"blind_id": next(ids), "label_id": lid, "batch": f"{tag}m{i:03d}", "repeat": False} for lid in chunk]
    again = rng.choice(S["label_id"].to_numpy(), size=n_rep, replace=False)
    for i, chunk in enumerate(np.array_split(again, int(np.ceil(n_rep / batch))), 1):
        rows += [{"blind_id": next(ids), "label_id": lid, "batch": f"{tag}r{i:03d}", "repeat": True} for lid in chunk]
    M = pd.DataFrame(rows)
    (workdir / "in").mkdir(parents=True, exist_ok=True)
    (workdir / "out").mkdir(exist_ok=True)
    shutil.copyfile(GOLD_DIR / "GUIDELINES_v2_scope.md", workdir / "guideline.md")
    (workdir / "instructions.md").write_text(INSTRUCTIONS)
    for b, g in M.groupby("batch"):
        items = [{"id": r.blind_id, "headline": t[r.label_id]} for r in g.itertuples()]
        (workdir / "in" / f"{b}.json").write_text(json.dumps({"headlines": items}, ensure_ascii=False, indent=1) + "\n")
    return M


def _blind_ids(n: int, rng) -> list[str]:
    out = set()
    while len(out) < n:
        out.add("".join(rng.choice(list("abcdefghjkmnpqrstuvwxyz23456789"), 6)))
    return sorted(out, key=lambda _: rng.random())


def check_batch(path: Path, ids: list[str]) -> tuple[list[dict], list[str]]:
    """Parse one output file; returns its records and every problem found (wrong ids, bad values, inconsistency)."""
    if not path.exists():
        return [], ["missing output file"]
    recs, problems = [], []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {n}: not JSON")
            continue
        if set(r) != {"id", *FIELDS}:
            problems.append(f"line {n}: keys {sorted(r)}")
            continue
        bad = [k for k, ok in FIELDS.items() if ok is not None and r[k] not in ok]
        if bad or not str(r["note"]).strip():
            problems.append(f"{r['id']}: bad {bad or ['note']}")
        if (r["label"] == "none") != (r["category"] == "none") or (r["label"] == "borderline") != (
                r["borderline_type"] != "none"):
            problems.append(f"{r['id']}: label, category and borderline_type disagree")
        recs.append(r)
    got = [r["id"] for r in recs]
    if sorted(got) != sorted(ids):
        problems.append(f"ids differ: {len(set(ids) - set(got))} missing, {len(set(got) - set(ids))} unexpected, "
                        f"{len(got) - len(set(got))} duplicated")
    return recs, problems


def table(S: pd.DataFrame, M: pd.DataFrame, recs: dict, models: dict) -> pd.DataFrame:
    """The sample with its main-batch labels. recs: blind id -> record; models: batch -> model id."""
    main = M[~M["repeat"]]
    rows = [{"label_id": r.label_id, **{f"llm_{k}": recs[r.blind_id][k] for k in FIELDS}, "llm_model": models[r.batch],
             "llm_batch": r.batch, "llm_blind_id": r.blind_id, "llm_fallback": False, "llm_usd": None}
            for r in main.itertuples()]
    return S.merge(pd.DataFrame(rows), on="label_id", validate="1:1")


def carry(S: pd.DataFrame, *labelled: pd.DataFrame) -> pd.DataFrame:
    """Label sample S with the labels of earlier rounds and this one: each title keeps the one label it got, and takes
    its weight from S."""
    llm = [c for c in labelled[0] if c.startswith("llm_")]
    got = pd.concat([t[["label_id", *llm]] for t in labelled], ignore_index=True)
    T = S.merge(got, on="label_id", how="left", validate="1:1")
    if T["llm_label"].isna().any():
        raise SystemExit(f"{int(T['llm_label'].isna().sum())} titles of the sample have no label")
    return T


def consistency(M: pd.DataFrame, recs: dict) -> dict:
    """Agreement between each repeated title's main label and its repeat label."""
    first = M[~M["repeat"]].set_index("label_id")["blind_id"]
    rep = M[M["repeat"]]
    a = pd.DataFrame([recs[first[r.label_id]] for r in rep.itertuples()])
    b = pd.DataFrame([recs[r.blind_id] for r in rep.itertuples()])
    same = lambda x, y: float((x.to_numpy() == y.to_numpy()).mean())     # noqa: E731
    rel = lambda d: d["label"] == "relevant"                             # noqa: E731
    pos = lambda d: d["label"] != "none"                                 # noqa: E731
    po = same(a["label"], b["label"])
    pa, pb = a["label"].value_counts(normalize=True), b["label"].value_counts(normalize=True)
    pe = float(sum(pa.get(k, 0) * pb.get(k, 0) for k in LABELS))
    return {"n": len(rep), "label_agree": po, "label_kappa": (po - pe) / (1 - pe) if pe < 1 else 1.0,
            "relevant_vs_rest_agree": same(rel(a), rel(b)), "relevant_or_borderline_vs_none_agree": same(pos(a), pos(b)),
            "category_agree": same(a["category"], b["category"]),
            "confusion": pd.crosstab(a["label"].rename("main"), b["label"].rename("repeat")).to_dict()}
