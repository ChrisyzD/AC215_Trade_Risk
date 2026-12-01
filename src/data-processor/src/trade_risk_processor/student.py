"""Layer 2 scored by the Jev student: the model this project distilled from Jev's answers (src/model-training),
registered in the Vertex AI Model Registry and served by src/model-deploy.

The student reads what Jev reads minus the date (title, source, URL, locations, organizations) and returns the same
score, the mean of 1 - P(none) and P(trade effect), with the three category probabilities. Its keep threshold is its
own: the score that keeps 12% of the validation week, as 0.605 does for Jev (the API reports it, and each run records
it). On the test week it kept 0.953 of the relevant articles at that budget against Jev's 0.967; policy the same,
disruption 0.911 against 0.947 (experiments/student/README.md). It gives no tags (sector, stage, ...): layer 3 reads
those from the article itself.

One HTTP call scores up to BATCH articles, so a 15-minute batch is one call. A call that fails is tried again; a
service that stays down fails the run, as Jev's outage does: nothing is published without scores.
"""

import logging
import time

import httpx

from trade_risk_processor import config
from trade_risk_processor.jev_lab.inputs import names

log = logging.getLogger(__name__)

BATCH = 256                # the API's limit per call
QUESTION_SET = "jev_student"


# The API's limits per field. A longer value is cut, not refused: the model reads the first 64 tokens only, and one
# refused article would stop the whole batch (2026-12-01: a page whose "title" was its 1,659-character body)
TITLE_MAX, SOURCE_MAX, URL_MAX, NAMES_MAX = 1000, 300, 3000, 50


def article(r) -> dict:
    """One layer-1 row (layer2.COLUMNS) as the API's input, within the API's limits."""
    title = (r.title if isinstance(r.title, str) else "").strip()[:TITLE_MAX] or "(no title)"
    return {"title": title, "source": (r.SourceCommonName or "")[:SOURCE_MAX],
            "url": (r.DocumentIdentifier or "")[:URL_MAX],
            "locations": names(r.Locations, loc=True)[:NAMES_MAX], "organizations": names(r.Organizations)[:NAMES_MAX]}


def _client(transport=None) -> httpx.Client:
    return httpx.Client(base_url=config.STUDENT_URL, timeout=config.STUDENT_TIMEOUT_S, transport=transport)


def _call(client: httpx.Client, method: str, path: str, **kw) -> dict:
    last = None
    for attempt in range(config.STUDENT_ATTEMPTS):
        if attempt:
            time.sleep(config.STUDENT_RETRY_WAIT_S * 2 ** (attempt - 1))
        try:
            r = client.request(method, path, **kw)
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()                 # a 4xx is our mistake: no retry
                return r.json()
            last = f"HTTP {r.status_code}"
        except httpx.HTTPStatusError:
            raise
        except httpx.HTTPError as e:
            last = f"{type(e).__name__}: {e}"
        log.warning("student API %s %s failed (%s), attempt %d of %d", method, path, last, attempt + 1,
                    config.STUDENT_ATTEMPTS)
    raise SystemExit(f"the student API at {config.STUDENT_URL} did not answer {path} after {config.STUDENT_ATTEMPTS} "
                     f"attempts ({last}); no layer-2 run is published. Run it again later, or set LAYER2_SCORER=jev")


def model(transport=None) -> dict:
    """The served model: its run id, registry version and keep threshold."""
    with _client(transport) as c:
        m = _call(c, "GET", "/v1/model")
    return {"run_id": m["run_id"], "version": str((m.get("registry") or {}).get("version") or ""),
            "kind": m.get("kind"), "threshold": float(m["threshold"])}


def identity(m: dict) -> dict:
    """What a cached student score must have been written under to be reused: the model's run (layer2.cache_identity's
    shape, so the week's cache files and client.compatible work unchanged)."""
    return {"question_set": QUESTION_SET, "fingerprint": m["run_id"], "model": f"jev-student/{m['run_id']}"}


# The score of an article the API refused: not relevant, so it is never kept
REFUSED = {"score": 0.0, "p_policy": 0.0, "p_disruption": 0.0, "p_none": 1.0, "trade_effect": 0.0}


def _batch(client: httpx.Client, chunk: list[dict]) -> list[dict]:
    res = _call(client, "POST", "/v1/score/batch", json={"articles": chunk}).get("results") or []
    if len(res) != len(chunk):
        raise SystemExit(f"the student API returned {len(res)} scores for {len(chunk)} articles")
    return res


def score(articles: list[dict], transport=None) -> tuple[list[dict], int]:
    """The API's answer for every article, in order, and the number of HTTP calls made."""
    out, calls = [], 0
    with _client(transport) as c:
        for i in range(0, len(articles), BATCH):
            chunk = articles[i:i + BATCH]
            try:
                res = _batch(c, chunk)
                calls += 1
            except httpx.HTTPStatusError as e:
                if e.response.status_code != 422:
                    raise
                # The API refuses a whole batch for one article it cannot read. Each goes alone, so only that one
                # is lost: it is recorded as not relevant, and the live path goes on
                res = []
                for a in chunk:
                    try:
                        res += _batch(c, [a])
                    except httpx.HTTPStatusError as one:
                        if one.response.status_code != 422:
                            raise
                        log.warning("the student API refused one article, recorded as not relevant: %s (%s)",
                                    a.get("url") or a["title"][:80], one.response.text[:300])
                        res.append(dict(REFUSED))
                    calls += 1
            out += res
    return out, calls


def answers(s: dict) -> dict:
    """One student score in the shape of a Jev answer set, so layer2.fields reads it as it reads Jev's."""
    p = {"policy": float(s["p_policy"]), "disruption": float(s["p_disruption"]), "none": float(s["p_none"])}
    return {"category": {"choice": max(p, key=p.get), "confidence": max(p.values()), "probabilities": p},
            "trade_effect": {"noul": float(s["trade_effect"])}, "student_score": float(s["score"])}
