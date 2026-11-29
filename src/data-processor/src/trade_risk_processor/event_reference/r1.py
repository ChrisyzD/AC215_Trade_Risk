"""R1: independent event-mention extraction, one request per article (plus at most validation_retries re-asks)."""

import time

import pandas as pd

from trade_risk_processor.event_protocol import contracts
from trade_risk_processor.event_reference import client as cl
from trade_risk_processor.event_reference import config as cfg
from trade_risk_processor.event_reference import inputs, prompts, validate
from trade_risk_processor.event_reference import tables as tables_
from trade_risk_processor.event_reference.validate import norm


def body(a: inputs.Article, system: str, settings: dict, extra: str = "") -> dict:
    return {"model": settings["model"], "system": system, "contents": inputs.render(a) + extra,
            "config": {"response_mime_type": "application/json", "response_json_schema": prompts.R1_SCHEMA,
                       "thinking_level": settings["thinking_level"],
                       "max_output_tokens": settings["max_output_tokens"]["r1"], "seed": settings["seed"]}}


def annotate(a: inputs.Article, client, cache, budget, settings: dict, system: str, sleep=time.sleep) -> dict:
    """{status, answer, warnings, calls}: status ok | no_events | invalid_output | api_error | budget_stopped |
    offline. Zero mentions is a valid answer (no_events); a non-empty answer needs a primary mention and keeps every
    secondary one (validate.r1)."""
    price = cfg.PRICING[settings["model"]]
    calls, extra = [], ""
    for rnd in range(settings["validation_retries"] + 1):
        rec = cl.call(client, body(a, system, settings, extra), cache, budget, price, settings, cfg.BUDGET,
                      {"stage": "r1", "item": a.article_id, "round": rnd}, sleep=sleep)
        if rec["status"] != "ok":
            calls.append(cl.call_row("r1", a.article_id, rnd, rec, [], price))
            return {"status": rec["status"], "error": rec.get("error"), "calls": calls}
        resp = rec["response"]
        fr = resp.get("finish_reason")
        if fr in cl.TERMINAL:
            errors = [f"{cl.TERMINAL[fr]} (finish_reason {fr})"]
        else:
            x, errors = validate.parse(cl.response_text(resp))
            if x is not None:
                errors, warnings = validate.r1(x, a)
        calls.append(cl.call_row("r1", a.article_id, rnd, rec, errors, price))
        if not errors:
            return {"status": "ok" if x["events"] else "no_events", "answer": x, "warnings": warnings,
                    "calls": calls}
        if fr in cl.TERMINAL:          # a re-ask of the same size would end the same way
            break
        extra = prompts.feedback(errors)
    return {"status": "invalid_output", "error": "; ".join(calls[-1]["errors"])[:500], "calls": calls}


def mention_rows(a: inputs.Article, x: dict, warnings: list[str], run_id: str, created_at) -> tuple[list, list]:
    """REFERENCE_MENTIONS rows and MENTION_FLAGS rows, in a canonical order (primary first, then first cited chunk,
    then description) with ids <run_id>:<article_id>:r<NN>."""
    pos = {lab: i for i, (lab, _, _) in enumerate(inputs.segments(a))}
    cid = {lab: c for lab, c, _ in inputs.segments(a)}
    ev = x["events"]
    order = sorted(range(len(ev)), key=lambda i: (not ev[i]["is_primary"],
                                                 min(pos[c] for c in ev[i]["supporting_chunks"]),
                                                 norm(ev[i]["description"])))
    mrows, frows = [], []
    for rank, i in enumerate(order):
        e = ev[i]
        mid = f"{run_id}:{a.article_id}:r{rank:02d}"
        mrows.append({
            "reference_mention_id": mid, "article_id": a.article_id, "mention_index": rank,
            "description": e["description"], "is_primary": bool(e["is_primary"]), "modality": e["modality"],
            "development_type": e["development_type"], "actor_type": e["actor_type"],
            "event_date": e["event_date"], "event_date_text": e["event_date_text"], "date_status": e["date_status"],
            "supporting_chunk_ids": [cid[c] for c in dict.fromkeys(sorted(e["supporting_chunks"], key=pos.get))],
            "evidence_quote": e["evidence_quote"], "annotation_source": "llm_reference",
            "annotator": cfg.LLM["model"], "review_status": "unreviewed", "annotation_run_id": run_id,
            "guideline_version": cfg.GUIDELINE["version"], "created_at": created_at})
        frows.append({"reference_mention_id": mid, "model_uncertain": bool(e["model_uncertain"]),
                      "model_note": e["model_note"],
                      "warnings": [w.split(": ", 1)[1] for w in warnings if w.startswith(f"event {i}: ")]})
    return mrows, frows


def tables(results: dict, arts: dict, run_id: str, created_at) -> dict[str, pd.DataFrame]:
    A, M, F, C = [], [], [], []
    for aid in sorted(results):
        r = results[aid]
        C += r["calls"]
        x = r.get("answer")
        mrows, frows = mention_rows(arts[aid], x, r.get("warnings", []), run_id, created_at) if x else ([], [])
        M += mrows
        F += frows
        A.append({"article_id": aid, "annotation_run_id": run_id, "status": r["status"], "n_mentions": len(mrows),
                  "no_event_reason": (x or {}).get("no_event_reason") if r["status"] == "no_events" else None,
                  "review_status": "unreviewed", "annotator": cfg.LLM["model"],
                  "guideline_version": cfg.GUIDELINE["version"], "created_at": created_at})
    return {"reference_articles.parquet": pd.DataFrame(A, columns=contracts.REFERENCE_ARTICLES.names),
            "reference_mentions.parquet": pd.DataFrame(M, columns=contracts.REFERENCE_MENTIONS.names),
            "mention_flags.parquet": pd.DataFrame(F, columns=tables_.MENTION_FLAGS.names),
            "calls.parquet": pd.DataFrame(C, columns=tables_.CALLS.names)}
