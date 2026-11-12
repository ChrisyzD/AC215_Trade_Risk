"""Reference labels for layer 3: blind Claude Code subagents label sampled articles from exactly what Gemini is sent,
following experiments/layer3/GUIDELINE.md (the part between its labeller markers).

Each batch of BATCH articles is labelled in a clean subagent context. The subagent sees only:

- workdir/guideline.md and workdir/instructions.md;
- its input file workdir/in/<batch>.json.

The input file holds random ids and, for each article, the title, source, date seen, URL words, and the text (capped
at the processor's TEXT_CAP) or, when no text was fetched, the place and organisation names of its GKG card. The
subagent sees no Jev score, no Gemini answer and no project background. It writes one JSON line per article to
workdir/out/<batch>.jsonl.

Repeat batches (<tag>r...) hold REPEAT_SHARE of the articles again under new ids, to measure how consistent the
labeller is. The private map (blind id -> row) lives outside the workdir. The orchestrator records each batch's model,
effort and token use in workdir/models.json (`label-record`). A label is flattened with layer3.normalise, the same
function that flattens Gemini's answers, so the two compare field by field.
"""

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from trade_risk_processor import layer3
from trade_risk_processor.layer1_eval.label import _blind_ids
from trade_risk_processor.layer3_eval import config, data
from trade_risk_processor.layer3_vocab import (BORDERLINE_TYPES, CATEGORIES, CHOKEPOINTS, DIRECTIONS,
                                               DISRUPTION_STATUSES, DISRUPTION_TYPES, EVIDENCE, INSTRUMENTS, LABELS,
                                               SECTORS, STAGES)

BATCH = 20
REPEAT_SHARE = 0.10
CONFIDENCE = ("high", "medium", "low")
KEYS = ("id", "label", "category", "borderline_type", "text_ok", "confidence", "sectors", "note", "policy",
        "disruption")
POLICY_KEYS = ("implementers", "affected", "instrument", "direction", "stage", "evidence", "products", "hs_codes",
               "effective_date", "measure_name", "more_measures")
DISRUPTION_KEYS = ("disruption_type", "countries", "place", "chokepoint", "status")
CODE = re.compile(r"^(?:[A-Z]{2}|EU|ALL)$")

INSTRUCTIONS = """# Task

Label each news article in your input file using the guideline in guideline.md.

Read every article yourself, one at a time, and decide. Do not write or run code, and do not use keyword lists or any
other mechanical rule. Do not look anything up, and do not open any file other than guideline.md, this file and your
input file.

Each article has an id, its title, source, the date it was seen ("seen"), the words of its URL and either its text
or, when the text could not be fetched, the places and organisations it names. Judge the article's main story from
the text. Use the title when there is no text or the text is not the article.

For each article give the fields of guideline.md:

- label, category, borderline_type (null unless the label is borderline), text_ok, sectors, note;
- confidence: high, medium or low, about the label;
- policy: an object with the policy fields when the label is relevant and the category is policy, null otherwise;
- disruption: an object with the disruption fields when the label is relevant and the category is disruption, null
  otherwise.

# Output

One JSON object per line, one line per input article, in the input order, with exactly these keys:

{"id": "...", "label": "...", "category": "...", "borderline_type": null, "text_ok": true, "confidence": "...", "sectors": ["..."], "note": "...", "policy": null, "disruption": null}

policy, when given, has exactly these keys:

{"implementers": ["..."], "affected": ["..."], "instrument": "...", "direction": "...", "stage": "...", "evidence": "...", "products": "..." or null, "hs_codes": [], "effective_date": "YYYY-MM-DD" or "YYYY-MM" or null, "measure_name": "..." or null, "more_measures": false}

disruption, when given, has exactly these keys:

{"disruption_type": "...", "countries": ["..."], "place": "..." or null, "chokepoint": "...", "status": "..."}

Write all lines to your output file with a single Write call.
"""

TASK = """You are labelling news articles. Your working folder is {workdir}.

Read {workdir}/instructions.md and {workdir}/guideline.md, then your input file {workdir}/in/{batch}.json. Follow the
instructions exactly and write your output to {workdir}/out/{batch}.jsonl with a single Write call. Do not open any
other file, and do not write or run code."""


def guideline_text() -> str:
    """The labellers' copy of GUIDELINE.md: only the part between its labeller markers."""
    text = (config.EXP / "GUIDELINE.md").read_text()
    m = re.search(r"<!-- labeller: begin -->\n(.*?)<!-- labeller: end -->", text, re.S)
    if not m:
        raise SystemExit("GUIDELINE.md has no labeller markers")
    return "# Labelling guideline\n\n" + m.group(1).strip() + "\n"


def payloads(week: str, row_ids) -> dict[int, dict]:
    """row_id -> what the labeller sees of the article: the same fields as Gemini's input (layer3.state)."""
    A = data.articles(week, row_ids).reset_index()
    texts = data.chosen_texts(week)
    out = {}
    for r in A.itertuples():
        st = layer3.state(r, texts.get(r.DocumentIdentifier))
        p = {"title": st.get("title"), "source": st.get("source"), "seen": st.get("date"),
             "url_words": st.get("url_words")}
        if "text" in st:
            p["text"] = st["text"]
        else:
            p |= {"text": None, "places": st.get("locations", []), "organisations": st.get("organizations", [])}
        out[int(r.row_id)] = p
    return out


def make_batches(week: str, row_ids, workdir: Path, map_path: Path, tag: str, batch: int = BATCH,
                 repeat_share: float = REPEAT_SHARE, seed: int = config.SEED) -> pd.DataFrame:
    """Write the blind batches of these rows into workdir and the private map to map_path; returns the map (blind_id,
    week, row_id, batch, repeat). Main batches <tag>m001.. hold every row once; repeat batches <tag>r001.. hold a
    random repeat_share of them again under new ids."""
    if map_path.exists():
        raise SystemExit(f"{map_path} exists: this round's batches were made already")
    row_ids = [int(r) for r in row_ids]
    rng = np.random.default_rng([seed, int(week), len(row_ids)])
    n_rep = int(round(len(row_ids) * repeat_share))
    ids = iter(_blind_ids(len(row_ids) + n_rep, rng))
    order = np.asarray(row_ids)[rng.permutation(len(row_ids))]
    rows = []
    for i, chunk in enumerate(np.array_split(order, int(np.ceil(len(order) / batch))), 1):
        rows += [{"blind_id": next(ids), "row_id": int(r), "batch": f"{tag}m{i:03d}", "repeat": False} for r in chunk]
    if n_rep:
        again = rng.choice(np.asarray(row_ids), size=n_rep, replace=False)
        for i, chunk in enumerate(np.array_split(again, int(np.ceil(n_rep / batch))), 1):
            rows += [{"blind_id": next(ids), "row_id": int(r), "batch": f"{tag}r{i:03d}", "repeat": True}
                     for r in chunk]
    M = pd.DataFrame(rows)
    M.insert(1, "week", week)
    P = payloads(week, row_ids)
    (workdir / "in").mkdir(parents=True, exist_ok=True)
    (workdir / "out").mkdir(exist_ok=True)
    (workdir / "guideline.md").write_text(guideline_text())
    (workdir / "instructions.md").write_text(INSTRUCTIONS)
    for b, g in M.groupby("batch"):
        items = [{"id": r.blind_id, **P[r.row_id]} for r in g.itertuples()]
        (workdir / "in" / f"{b}.json").write_text(json.dumps({"articles": items}, ensure_ascii=False, indent=1) + "\n")
    map_path.parent.mkdir(parents=True, exist_ok=True)
    M.to_parquet(map_path, index=False)
    return M


def _check(r: dict) -> list[str]:
    """Problems of one labelled article (values, types, and fields that must agree with the label)."""
    bad = []
    if r["label"] not in LABELS or r["category"] not in CATEGORIES:
        return [f"{r['id']}: label {r['label']!r} or category {r['category']!r}"]
    if (r["label"] == "none") != (r["category"] == "none"):
        bad.append(f"{r['id']}: label and category disagree")
    if r["label"] == "borderline":
        if r["borderline_type"] not in BORDERLINE_TYPES:
            bad.append(f"{r['id']}: borderline_type {r['borderline_type']!r}")
    elif r["borderline_type"] is not None:
        bad.append(f"{r['id']}: borderline_type set on a {r['label']} article")
    if not isinstance(r["text_ok"], bool) or r["confidence"] not in CONFIDENCE:
        bad.append(f"{r['id']}: text_ok or confidence")
    if not isinstance(r["sectors"], list) or not set(r["sectors"]) <= set(SECTORS) or len(r["sectors"]) > 3:
        bad.append(f"{r['id']}: sectors {r['sectors']!r}")
    if not isinstance(r["note"], str) or not r["note"].strip():
        bad.append(f"{r['id']}: note")
    want_p = (r["label"], r["category"]) == ("relevant", "policy")
    want_d = (r["label"], r["category"]) == ("relevant", "disruption")
    p, d = r["policy"], r["disruption"]
    if want_p != isinstance(p, dict) or (p is not None and not want_p):
        bad.append(f"{r['id']}: policy must be an object exactly when relevant policy")
    elif want_p:
        if set(p) != set(POLICY_KEYS):
            bad.append(f"{r['id']}: policy keys {sorted(p)}")
        else:
            ok = (all(isinstance(p[k], list) and all(isinstance(c, str) and CODE.match(c) for c in p[k])
                      for k in ("implementers", "affected"))
                  and p["instrument"] in INSTRUMENTS and p["direction"] in DIRECTIONS and p["stage"] in STAGES
                  and p["evidence"] in EVIDENCE and isinstance(p["more_measures"], bool)
                  and isinstance(p["hs_codes"], list) and all(re.fullmatch(r"\d{2}|\d{4}", str(c)) for c in p["hs_codes"])
                  and (p["effective_date"] is None or re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", str(p["effective_date"])))
                  and all(p[k] is None or isinstance(p[k], str) for k in ("products", "measure_name")))
            if not ok:
                bad.append(f"{r['id']}: a policy value is not allowed")
    if want_d != isinstance(d, dict) or (d is not None and not want_d):
        bad.append(f"{r['id']}: disruption must be an object exactly when relevant disruption")
    elif want_d:
        if set(d) != set(DISRUPTION_KEYS):
            bad.append(f"{r['id']}: disruption keys {sorted(d)}")
        elif not (d["disruption_type"] in DISRUPTION_TYPES and d["chokepoint"] in CHOKEPOINTS
                  and d["status"] in DISRUPTION_STATUSES and isinstance(d["countries"], list)
                  and all(isinstance(c, str) and CODE.match(c) for c in d["countries"])
                  and (d["place"] is None or isinstance(d["place"], str))):
            bad.append(f"{r['id']}: a disruption value is not allowed")
    return bad


def check_batch(path: Path, ids: list[str]) -> tuple[list[dict], list[str]]:
    """One output file's records and every problem found: unreadable lines, wrong keys, bad values, wrong ids."""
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
        if not isinstance(r, dict) or set(r) != set(KEYS):
            problems.append(f"line {n}: keys {sorted(r) if isinstance(r, dict) else type(r).__name__}")
            continue
        problems += _check(r)
        recs.append(r)
    got = [r["id"] for r in recs]
    if sorted(got) != sorted(ids):
        problems.append(f"ids differ: {len(set(ids) - set(got))} missing, {len(set(got) - set(ids))} unexpected, "
                        f"{len(got) - len(set(got))} duplicated")
    return recs, problems


def answers(M: pd.DataFrame, workdir: Path) -> tuple[dict, dict, dict]:
    """Every batch's checked records by blind id, the record of each batch in models.json, and the problems by batch
    (empty when every batch is complete and valid)."""
    models_file = workdir / "models.json"
    models = json.loads(models_file.read_text()) if models_file.exists() else {}
    recs, bad = {}, {}
    for b, g in M.groupby("batch"):
        rs, problems = check_batch(workdir / "out" / f"{b}.jsonl", g["blind_id"].tolist())
        if not problems and b not in models:
            problems = ["no model recorded in models.json (label-record)"]
        if problems:
            bad[b] = problems
        recs.update({x["id"]: x for x in rs})
    return recs, models, bad


def table(M: pd.DataFrame, recs: dict, models: dict) -> pd.DataFrame:
    """One row per labelled article (its main batch): the label flattened like a Gemini answer (layer3.normalise),
    the labeller's confidence and note, and the batch's model and effort."""
    rows = []
    for r in M[~M["repeat"]].itertuples():
        x = recs[r.blind_id]
        flat, repairs = layer3.normalise(x)
        rows.append({"week": r.week, "row_id": r.row_id, **flat, "confidence": x["confidence"],
                     "relevant": flat["label"] == "relevant", "repairs": repairs, "batch": r.batch,
                     "blind_id": r.blind_id, "model": models[r.batch]["model"], "effort": models[r.batch]["effort"]})
    return pd.DataFrame(rows).sort_values("row_id").reset_index(drop=True)


def consistency(M: pd.DataFrame, recs: dict) -> dict:
    """Agreement between each repeated article's main label and its repeat: label, label and category, and kappa."""
    rep = M[M["repeat"]]
    if rep.empty:
        return {"n": 0}
    first = M[~M["repeat"]].set_index("row_id")["blind_id"]
    a = pd.DataFrame([recs[first[r.row_id]] for r in rep.itertuples()])
    b = pd.DataFrame([recs[r.blind_id] for r in rep.itertuples()])
    po = float((a["label"].to_numpy() == b["label"].to_numpy()).mean())
    pa, pb = a["label"].value_counts(normalize=True), b["label"].value_counts(normalize=True)
    pe = float(sum(pa.get(k, 0) * pb.get(k, 0) for k in LABELS))
    both = (a["label"] + "/" + a["category"]).to_numpy() == (b["label"] + "/" + b["category"]).to_numpy()
    return {"n": len(rep), "label_agree": po, "label_kappa": (po - pe) / (1 - pe) if pe < 1 else 1.0,
            "label_category_agree": float(both.mean()),
            "relevant_agree": float(((a["label"] == "relevant").to_numpy() == (b["label"] == "relevant").to_numpy()).mean())}
