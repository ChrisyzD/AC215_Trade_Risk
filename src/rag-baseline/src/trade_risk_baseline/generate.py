"""The Gemini call: retrieved documents in, validated alerts out.

Two guards matter here.

* The model cites documents by GKG record id only. ``verify_citations`` drops any alert
  carrying an id that was not in the retrieval set, so a citation cannot be fabricated --
  the URL is filled in from our own data afterwards.
* Free-tier rate limits are absorbed by backoff, so a full run needs no babysitting.
"""

import logging
import time
from datetime import date, datetime, timezone

import pandas as pd

from trade_risk_baseline import config, fulltext, pit, retrieve, schema, trace
from trade_risk_baseline.schema import Alert, Citation, LLMAlert, LLMAlertBatch

log = logging.getLogger(__name__)

PROMPT_TEMPLATE = """You are a trade-policy analyst preparing an early-warning brief for US small and mid-sized importers.

AS-OF DATE: {as_of}
You know nothing that happened after {as_of}. Every document below was visible before that
instant. Do not use knowledge of later events even if you have it.

TASK
From the documents below, identify distinct trade-policy MEASURES relevant to this question:
"{query}"

A measure is one government action carrying one policy instrument -- a tariff change, an
investigation, an export control, a subsidy scheme. Do not emit one alert per article:
several articles usually cover the same measure, and one article can cover several. Merge
coverage of the same measure into a single alert citing all of its articles.

If the documents support no concrete measure, return an empty list. That is a correct
answer, not a failure. Do not pad.

PROBABILITY
For each measure, estimate the probability it is IN FORCE within 8 weeks of {as_of}, that
is on or before {horizon_end}.
- If it is already in force on {as_of}, set already_in_force_at_issue true and give the
  probability it is still in force at {horizon_end}.
- Reason from what the documents actually say: the stage reached, any stated effective
  date, and the procedure that still has to run. A rumour with no legal vehicle is not 0.5
  by default; a measure already published with an effective date inside the window is not 0.9.
- probability_rationale must point at the specific evidence. Do not restate the number.

FIELD GUIDANCE
- implementer / affected_markets: ISO 3166-1 alpha-2 (GB = United Kingdom, AU = Australia,
  CN = China, JP = Japan), or EU for European Union-level measures.
- instrument_group follows Global Trade Alert's families:
    import_barrier           tariffs, tariff-rate quotas, import quotas, bans, licensing
    export_barrier           export taxes, bans, quotas, licensing, export controls
    trade_defence            anti-dumping, countervailing duties, safeguards
    subsidy                  subsidies and state aid
    localisation_requirement local content rules, procurement localisation
    fdi_restriction          inbound investment screening and restrictions
    export_promotion         export subsidies, export credit
    sps_tbt                  sanitary/phytosanitary and technical barriers
- direction: restrictive if the measure discriminates against foreign commercial
  interests; liberalising if it opens trade on a non-discriminatory basis.
- stage, in increasing order of commitment:
    rumor     floated or speculated, no legal vehicle
    proposal  formally proposed, under consultation, or an investigation opened
    passed    adopted, determined or signed, but not yet effective
    in_force  already applying
- hs_codes: HS-2 or HS-4, digits only, and only where the documents support them. Leave
  the list empty rather than guessing. product_text carries the goods in plain words.
- product_scope: all_products where the measure is not product-specific.
- severity: judge the impact on a US small or mid-sized importer.

CITATIONS
Cite only by the GKG RECORD ID shown in brackets with each document. At least one per
alert, and only ids from the list below. Never invent an id or a URL.

DOCUMENTS
{documents}
"""


def render_documents(docs: pd.DataFrame, bodies: dict[str, str]) -> tuple[str, dict[str, str]]:
    """Format retrieved documents for the prompt; report which text each one contributed."""
    blocks, sources = [], {}
    when = pd.to_datetime(docs["crawl_time"], utc=True).dt.strftime("%Y-%m-%d %H:%M UTC")
    for i in range(len(docs)):
        r = docs.iloc[i]
        rid = r["GKGRECORDID"]
        body = (bodies or {}).get(r["DocumentIdentifier"], "")
        sources[rid] = "full_text" if body else "gkg_card"
        text = body if body else r["card"]
        blocks.append(
            f"[{rid}] {r['title']}\n"
            f"  source: {r['SourceCommonName']} | visible: {when.iloc[i]}\n"
            f"  {text.strip()}"
        )
    return "\n\n".join(blocks), sources


def build_prompt(query: str, as_of: date, docs: pd.DataFrame, bodies: dict[str, str]) -> tuple[str, dict[str, str]]:
    rendered, sources = render_documents(docs, bodies)
    prompt = PROMPT_TEMPLATE.format(
        as_of=as_of.isoformat(),
        horizon_end=schema.horizon_end(as_of).isoformat(),
        query=query,
        documents=rendered,
    )
    return prompt, sources


def _client():
    from google import genai

    if not config.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set (expected in the repo-root .env)")
    return genai.Client(api_key=config.GEMINI_API_KEY)


def call_model(prompt: str, client=None) -> tuple[LLMAlertBatch, dict]:
    """One structured Gemini call, retrying on rate limits and transient server errors."""
    from google.genai import types

    client = client or _client()
    last: Exception | None = None

    for attempt in range(1, config.GEN_RETRIES + 1):
        started = time.monotonic()
        try:
            resp = client.models.generate_content(
                model=config.GEN_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=LLMAlertBatch,
                    temperature=config.TEMPERATURE,
                ),
            )
        except Exception as e:
            last = e
            if not _retryable(e) or attempt == config.GEN_RETRIES:
                raise
            delay = config.GEN_BACKOFF_S * 2 ** (attempt - 1)
            log.warning("gemini call failed (%s), retry %d/%d in %.0fs",
                        type(e).__name__, attempt, config.GEN_RETRIES - 1, delay)
            time.sleep(delay)
            continue

        batch = resp.parsed if isinstance(resp.parsed, LLMAlertBatch) else \
            LLMAlertBatch.model_validate_json(resp.text)
        usage = getattr(resp, "usage_metadata", None)
        meta = {
            "model_version": getattr(resp, "model_version", "") or "",
            "raw_output": resp.text,
            "latency_ms": round((time.monotonic() - started) * 1000),
            "usage": {
                "prompt_tokens": getattr(usage, "prompt_token_count", None),
                "output_tokens": getattr(usage, "candidates_token_count", None),
                "total_tokens": getattr(usage, "total_token_count", None),
            } if usage else None,
            "attempts": attempt,
        }
        return batch, meta

    raise last if last else RuntimeError("unreachable")


# 429 is a rate limit and clears on its own. 402 also reports RESOURCE_EXHAUSTED but means
# the billing account is empty, which no amount of waiting fixes -- retrying it just burns
# 30 seconds before reporting the same thing.
RETRY_STATUS = frozenset({408, 429, 500, 502, 503, 504})
FATAL_STATUS = frozenset({400, 401, 402, 403, 404, 422})


def _status_code(e: Exception) -> int | None:
    code = getattr(e, "code", None)
    if isinstance(code, int):
        return code
    head = f"{e}".lstrip()[:3]
    return int(head) if head.isdigit() else None


def _retryable(e: Exception) -> bool:
    code = _status_code(e)
    if code is not None:
        return code in RETRY_STATUS
    text = f"{type(e).__name__} {e}".lower()
    if any(s in text for s in ("connect", "read timeout", "transport", "temporarily")):
        return True
    return False


def verify_citations(
    batch: LLMAlertBatch, allowed: set[str]
) -> tuple[list[LLMAlert], list[dict]]:
    """Split the batch into alerts whose citations all exist, and the ones that do not.

    This is the anti-hallucination gate: an id the model was never shown means the alert
    is not grounded in the retrieval set, so it is discarded rather than repaired.
    """
    kept, dropped = [], []
    for a in batch.alerts:
        bad = [c for c in a.citation_ids if c not in allowed]
        if bad:
            dropped.append({"reason": "unknown_citation_ids", "ids": bad,
                            "measure_summary": a.measure_summary})
        else:
            kept.append(a)
    return kept, dropped


def to_alerts(
    llm_alerts: list[LLMAlert],
    docs: pd.DataFrame,
    text_sources: dict[str, str],
    *,
    as_of: date,
    run_index: int,
    query_id: str,
    model_version: str,
) -> tuple[list[Alert], list[dict]]:
    """Hydrate model output into stored alerts, filling citations from our own data.

    Returns the alerts plus a note of any HS codes that failed validation and were dropped.
    """
    by_id = docs.set_index("GKGRECORDID")
    generated_at = datetime.now(timezone.utc)
    out, bad_hs = [], []
    for a in llm_alerts:
        # The model is asked for HS-2/HS-4 but sometimes offers HS-6 or prose. Drop what
        # does not validate rather than failing the whole alert; the trace records it.
        clean_hs = [c for c in a.hs_codes if schema.valid_hs(c)]
        if len(clean_hs) != len(a.hs_codes):
            bad_hs.append({"measure_summary": a.measure_summary,
                           "rejected": [c for c in a.hs_codes if not schema.valid_hs(c)]})
            a = a.model_copy(update={"hs_codes": clean_hs})
        citations = []
        for rid in dict.fromkeys(a.citation_ids):
            r = by_id.loc[rid]
            citations.append(Citation(
                gkg_record_id=rid,
                url=r["DocumentIdentifier"],
                source=r["SourceCommonName"],
                available_at=pd.Timestamp(r["crawl_time"]).to_pydatetime(),
                text_source=text_sources.get(rid, "gkg_card"),
            ))
        out.append(Alert(
            alert_id=schema.make_alert_id(as_of, a.implementer, a.instrument_group,
                                          a.direction, a.hs_codes, a.product_scope,
                                          a.expected_effective_date, a.product_text),
            as_of=as_of,
            horizon_end=schema.horizon_end(as_of),
            run_index=run_index,
            query_id=query_id,
            citations=citations,
            model=config.GEN_MODEL,
            model_version=model_version,
            prompt_version=config.PROMPT_VERSION,
            embed_model=config.EMBED_MODEL,
            generated_at=generated_at,
            **a.model_dump(exclude={"citation_ids"}),
        ))
    return out, bad_hs


def run_query(
    query_id: str,
    query_text: str,
    as_of_value: str | date | datetime,
    *,
    lookback_days: int,
    run_index: int,
    index=None,
    client=None,
) -> tuple[list[Alert], dict]:
    """Retrieve, fetch bodies, call the model, verify, and build the trace record."""
    as_of_dt = pit.parse_as_of(as_of_value)
    as_of = as_of_dt.date()

    hits = retrieve.search(query_text, as_of_dt, lookback_days, index=index)
    docs = retrieve.dedupe_for_prompt(hits)

    record: dict = {
        "call_id": f"{as_of.isoformat()}|{query_id}|r{run_index}",
        "ts": datetime.now(timezone.utc).isoformat(),
        "as_of": as_of.isoformat(),
        "lookback_days": lookback_days,
        "query_id": query_id,
        "query_text": query_text,
        "run_index": run_index,
        "prompt_version": config.PROMPT_VERSION,
        "model": config.GEN_MODEL,
        "temperature": config.TEMPERATURE,
        "embed_model": config.EMBED_MODEL,
        "embed_revision": config.EMBED_REVISION,
    }

    if docs.empty:
        record |= {"retrieved": [], "error": "no_documents_visible", "parsed_alerts": [],
                   "dropped_alerts": []}
        return [], record

    bodies = fulltext.fetch_many(docs["DocumentIdentifier"].tolist())
    prompt, text_sources = build_prompt(query_text, as_of, docs, bodies)

    record["retrieved"] = [
        {"gkg_record_id": r["GKGRECORDID"], "score": round(float(r["score"]), 4),
         "available_at": pd.Timestamp(r["crawl_time"]).isoformat(),
         "text_source": text_sources.get(r["GKGRECORDID"], "gkg_card")}
        for _, r in docs.iterrows()
    ]
    record["fetched_at"] = fulltext.fetched_at()
    record["prompt"] = prompt

    try:
        batch, meta = call_model(prompt, client=client)
    except Exception as e:
        record |= {"error": repr(e), "parsed_alerts": [], "dropped_alerts": []}
        return [], record

    kept, dropped = verify_citations(batch, set(docs["GKGRECORDID"]))
    alerts, bad_hs = to_alerts(kept, docs, text_sources, as_of=as_of, run_index=run_index,
                               query_id=query_id, model_version=meta["model_version"])

    record |= meta
    record |= {
        "parsed_alerts": [a.model_dump(mode="json") for a in alerts],
        "dropped_alerts": dropped,
        "rejected_hs_codes": bad_hs,
        "error": None,
    }
    return alerts, record
