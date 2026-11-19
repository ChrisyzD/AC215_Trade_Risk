"""Stage D: the pipeline's output as one api-service Event (seed/events.jsonl format), for the frontend.

Run from src/forecaster after stages A-C:  uv run python scripts/e2e/d_build_event.py

One event per measure that the news linked to the registry (here: the pressure washer case). Its versions are
point-in-time: the version for Monday t uses news crawled by t, registry documents published by t, and a hazard model
refitted on weeks whose outcome was known by t. A new version is written when the stage, the probability (by 0.05 or
more), or the sources change. Evidence: the linked news articles and the Federal Register documents.
"""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from trade_risk_forecaster import tracks
from trade_risk_forecaster.hazard import WEEK, HazardModel

D = Path("data/e2e")
ADCVD = Path("../measure-registry/data/registry_adcvd")
CID = "adcvd-701-TA-684"
FR_URL = "https://www.federalregister.gov/d/{}"
STAGE_TEXT = {"itc_instituted": "ITC investigation instituted", "itc_prelim_aff": "ITC preliminary injury finding (affirmative)",
              "itc_final_phase": "ITC final phase under way"}
DOC_TEXT = {"itc_instituted": "ITC institutes AD/CVD investigations", "itc_prelim_aff": "ITC preliminary determination: affirmative",
            "itc_final_phase": "ITC schedules the final phase", "scheduled_effective": "ITC final determination: affirmative",
            "doc_initiated": "Commerce initiates investigations", "doc_prelim_aff": "Commerce preliminary determination: affirmative",
            "doc_prelim_postponed": "Commerce postpones its preliminary determination",
            "doc_final_aff": "Commerce final determination: affirmative",
            "doc_final_postponed": "Commerce postpones its final determination"}


def severity(p: float) -> str:
    return "high" if p >= 0.5 else "medium" if p >= 0.2 else "low"


def main() -> None:
    os.environ.setdefault("FORECASTER_REGISTRY_DIR", "../measure-registry/data/registry")
    panel = tracks.load("adcvd")
    case = panel[panel["candidate_id"] == CID].sort_values("t").reset_index(drop=True)
    eff = case["effective_date"].iloc[0]

    # evidence: linked news (stage C) + registry documents, each dated by when it became visible
    l3 = pd.read_parquet(D / "b_layer3.parquet").merge(
        pd.read_parquet(D / "b_layer1.parquet")[["GKGRECORDID", "title", "DocumentIdentifier", "SourceCommonName"]],
        on="GKGRECORDID")
    facts = json.loads((D / "facts.json").read_text())
    news_urls = {n["url"] for n in facts["news"]}
    news = l3[l3["DocumentIdentifier"].isin(news_urls)]
    evidence = [{"gkg_record_id": r.GKGRECORDID, "url": r.DocumentIdentifier, "source": r.SourceCommonName,
                 "title": r.title, "available_at": pd.Timestamp(r.crawl_time).isoformat(),
                 "text_source": r.text_source, "synthetic": False} for r in news.itertuples()]
    ev = pd.read_parquet(ADCVD / "stage_events.parquet")
    ce = pd.read_parquet(ADCVD / "commerce_events.parquet")
    docs = pd.concat([ev[ev["candidate_id"] == CID], ce[ce["candidate_id"] == CID]])
    docs = docs.drop_duplicates("document_number").sort_values("available_at")
    for r in docs.itertuples():
        evidence.append({"gkg_record_id": f"fr-{r.document_number}", "url": FR_URL.format(r.document_number),
                         "source": "federalregister.gov", "title": f"[Official] {DOC_TEXT.get(r.stage, r.stage)}",
                         "available_at": pd.Timestamp(r.available_at).isoformat(), "text_source": "full_text",
                         "synthetic": False})
    evidence.sort(key=lambda e: e["available_at"])

    def seen(t: pd.Timestamp) -> list[str]:
        cut = pd.Timestamp(t, tz="UTC") + pd.Timedelta(days=1)
        return [e["gkg_record_id"] for e in evidence if pd.Timestamp(e["available_at"]) < cut]

    versions, last = [], None
    first_news = pd.Timestamp(min(e["available_at"] for e in evidence)).tz_convert(None).normalize()
    mondays = [first_news - pd.Timedelta(days=first_news.weekday())] + case["t"].tolist()
    for t in mondays:
        if t > eff:
            break
        rows = case[case["t"] == t]
        train = panel[panel["t"] + WEEK <= t]
        if rows.empty:  # news only: the petition is reported, nothing official yet
            stage_txt, p, p_dl, wk = "Petition reported in the news; no official notice yet", 0.0, 0.0, 0
            why = ("No Federal Register notice yet. By statute an AD/CVD order cannot follow a petition within 8 "
                   "weeks (the ITC and Commerce investigations come first), so the hazard model's chance is 0.")
        else:
            champ = HazardModel(c=2.0, groups=("stage", "dur_bins")).fit(train)
            dl = HazardModel(c=2.0, groups=("stage", "dur_bins", "deadline")).fit(train)
            p = float(champ.p_effective_within(rows, 8)[0])
            p_dl = float(dl.p_effective_within(rows, 8)[0])
            st, wk = rows["stage"].iloc[0], int(rows["weeks_in_stage"].iloc[0])
            stage_txt = STAGE_TEXT[st]
            why = (f"Hazard model refitted on {train['candidate_id'].nunique()} past AD/CVD cases (weeks settled by "
                   f"{t.date()}): {stage_txt.lower()}, week {wk} in this stage. Weekly chances chained over 8 weeks "
                   f"give {p:.0%}. With Commerce deadline windows (not promoted yet): {p_dl:.0%}.")
        ids = seen(t)
        key = (stage_txt, round(p / 0.05), len(ids))
        if last is not None and key == last:
            continue
        last = key
        versions.append({
            "version_no": len(versions) + 1, "as_of": str(t.date()), "horizon_end": str((t + pd.Timedelta(days=56)).date()),
            "stage": "proposal", "severity": severity(p), "prob_in_force_within_8w": round(p, 3),
            "probability_rationale": why, "expected_effective_date": None, "already_in_force_at_issue": False,
            "measure_summary": f"US antidumping and countervailing duty investigations on gas-powered pressure washers "
                               f"from China and Vietnam. {stage_txt}.",
            "evidence_ids": ids, "source_alert_ids": [], "synthetic": False})
    t_after = eff + pd.Timedelta(days=7 - eff.weekday())
    versions.append({
        "version_no": len(versions) + 1, "as_of": str(t_after.date()), "horizon_end": str((t_after + pd.Timedelta(days=56)).date()),
        "stage": "in_force", "severity": "high", "prob_in_force_within_8w": 1.0,
        "probability_rationale": f"ITC final affirmative determination published {eff.date()} (Vietnam).",
        "expected_effective_date": None, "already_in_force_at_issue": True,
        "measure_summary": "US AD/CVD order on gas-powered pressure washers from Vietnam: ITC final determination "
                           f"affirmative ({eff.date()}). China's final followed on 2024-02-09.",
        "evidence_ids": seen(t_after), "source_alert_ids": [], "synthetic": False})

    event = {
        "event_id": "ev-" + CID, "title": "United States: AD/CVD on gas-powered pressure washers from China and Vietnam",
        "implementer": "US", "affected_markets": ["CN", "other"], "instrument_group": "trade_defence",
        "direction": "restrictive", "product_text": "gas-powered pressure washers", "hs_codes": ["8424"],
        "product_scope": "specific", "sectors": ["machinery"], "impact_channel": "landed_cost",
        "versions": versions, "evidence": evidence, "gta": {"status": "unlinked", "intervention_id": None, "url": None},
        "settlement": {"settled_at": str(eff.date()), "outcome": "in_force", "actual_effective_date": str(eff.date()),
                       "source": "official", "note": f"Federal Register: ITC final affirmative determination ({CID})."},
        "synthetic": False,
        "provenance": {"kind": "pipeline", "baseline_run": None, "source_alert_ids": [], "hs_source": "model",
                       "built_at": datetime.now(UTC).isoformat(timespec="seconds"), "builder_version": "e2e-d-1",
                       "registry_id": CID,
                       "pipeline": "GDELT -> layer 1 -> layer 2 (Jev) -> layer 3 (Gemini) -> link v0 -> registry -> hazard"},
    }
    (D / "pipeline_events.jsonl").write_text(json.dumps(event, ensure_ascii=False) + "\n")
    print(f"{len(versions)} versions, {len(evidence)} evidence items -> {D / 'pipeline_events.jsonl'}")
    for v in versions:
        print(v["as_of"], v["stage"], v["prob_in_force_within_8w"], len(v["evidence_ids"]))


if __name__ == "__main__":
    main()
