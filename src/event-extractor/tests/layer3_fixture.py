"""A layer-3 day as the data processor leaves it on disk, written directly (the extractor never runs processor code):
layer-1 articles, layer-2 scores, the layer-3 run (judgments, texts, manifest with prompt.text_cap) and the fetch log.
Column names are the processor's (checked against a real layer-3 run by test_inputs' local-data test)."""

import hashlib
import json
from pathlib import Path

import pandas as pd

from trade_risk_event_extractor import runs, upstream

MON = "20261012"
CAP = 200                       # small, so some bodies are longer than what layer 3 sent

POLICY = {"summary": "s", "measure_name": "m", "instrument": "tariff", "direction": "restrict", "stage": "in_force",
          "evidence": "e", "products": "steel", "hs_codes": ["7208"], "effective_date": None, "implementers": ["US"],
          "affected": ["CN"], "more_measures": False}
DISRUPTION = {"disruption_type": "route_or_port_closure", "disruption_countries": ["NL"], "place": "Rotterdam",
              "chokepoint": "none", "disruption_status": "ongoing"}

# title -> (label, category, judge_status, text_source, text_ok, borderline_type, layer-3 fields)
ROWS = {
    "Steel tariff raised to 50 percent": ("relevant", "policy", "ok", "full_text", True, None, POLICY),
    "Tariff talks resume between the two governments": ("borderline", "policy", "ok", "full_text", True,
                                                         "summit_visit_investment_no_measure", {}),
    "Port of Rotterdam closed by strike": ("relevant", "disruption", "ok", "full_text", True, None, DISRUPTION),
    "Storm season may slow Gulf shipping": ("borderline", "disruption", "ok", "full_text", True,
                                            "commentary_no_measure", {}),
    "Oil prices rise on the week": ("none", "none", "ok", "full_text", True, None, {}),
    "Grain export ban extended": ("relevant", "policy", "ok", "gkg_card", None, None, POLICY),
    "Steel tariff decision page fails to load": ("relevant", "policy", "ok", "full_text", False, None, POLICY),
    "Customs rule change judged with an error": (None, None, "error", "full_text", None, None, {}),
}
L3_FIELDS = ["summary", "measure_name", "instrument", "direction", "stage", "evidence", "products", "hs_codes",
             "effective_date", "implementers", "affected", "more_measures", "sectors", "borderline_type", "note",
             *DISRUPTION]


def body(title: str) -> str:
    words = "officials confirmed traders reported shipments ports buyers suppliers analysts exporters importers".split()
    paras = [f"{title}. " + " ".join(f"{words[(i * 7 + j) % len(words)]}{i}{j}" for j in range(40)) + "."
             for i in range(4)]
    return "\n".join(paras)


def _publish(day_dir: Path, run_id: str, frames: dict, extra: dict) -> tuple[Path, dict]:
    tmp = runs.begin(day_dir, run_id)
    for name, df in frames.items():
        df.to_parquet(tmp / name, index=False)
    m = {"run_id": run_id, **extra,
         "outputs": {n: {"rows": len(df), "sha256": runs.sha256(tmp / n)} for n, df in frames.items()}}
    return runs.publish(day_dir, tmp, m), m


def write(data_dir: Path, day: str = MON, rows: dict = ROWS) -> dict:
    """The day's layer-1, layer-2 and layer-3 runs and fetch log under data_dir (the processor's layout)."""
    ids = {t: f"{day}-{i}" for i, t in enumerate(rows)}
    url = {t: f"https://site{i}.com/news/{i}" for i, t in enumerate(rows)}
    A1 = pd.DataFrame({"GKGRECORDID": list(ids.values()), "title": list(rows), "SourceCommonName":
                       [f"site{i}.com" for i in range(len(rows))], "DocumentIdentifier": list(url.values())})
    d1, m1 = _publish(data_dir / "processed/layer1" / day, "l1run", {"articles.parquet": A1}, {})
    S = pd.DataFrame({"GKGRECORDID": list(ids.values()), "score": 0.9, "p_policy": 0.5, "p_disruption": 0.3,
                      "p_none": 0.2, "category": [r[1] or "none" for r in rows.values()]})
    d2, m2 = _publish(data_dir / "processed/layer2" / day, "l2run", {"scores.parquet": S}, {})
    J, T, log = [], [], []
    for t, (label, cat, js, src, ok, bt, fields) in rows.items():
        text = body(t) if src == "full_text" else ""
        J.append({"GKGRECORDID": ids[t], "crawl_time": pd.Timestamp(f"{day} 06:00", tz="UTC"), "pub_date": "2026-10-11",
                  "available_at": pd.Timestamp(f"{day} 07:00", tz="UTC"), "text_source": src, "fetch_status": "ok",
                  "text_chars": min(len(text), CAP), "judge_status": js, "label": label, "category": cat,
                  "borderline_type": bt, "text_ok": ok, **{f: None for f in L3_FIELDS if f != "borderline_type"},
                  **fields})
        T.append({"GKGRECORDID": ids[t], "url": url[t], "final_url": url[t],
                  "text_sha256": hashlib.sha256(text[:CAP].encode()).hexdigest() if text else None})
        if text:
            log.append({"url": url[t], "attempt_at": "2026-10-12T07:00:00+00:00", "status": "ok", "text": text})
    J = pd.DataFrame(J).astype({"text_ok": "boolean"})
    m3x = {"layer1": {"run_id": m1["run_id"], "path": str(d1.relative_to(data_dir))},
           "layer2": {"run_id": m2["run_id"], "path": str(d2.relative_to(data_dir))},
           "prompt": {"profile": "quality", "name": "v1", "text_cap": CAP}}
    d3, m3 = _publish(data_dir / "processed/layer3" / day, "l3run",
                      {"judgments.parquet": J, "texts.parquet": pd.DataFrame(T)}, m3x)
    fl = data_dir / "processed/layer3/text" / upstream.week_start(day) / "batch.jsonl"
    fl.parent.mkdir(parents=True, exist_ok=True)
    fl.write_text("".join(json.dumps(a) + "\n" for a in log))
    return {"ids": ids, "urls": url, "layer3": (d3, m3)}
