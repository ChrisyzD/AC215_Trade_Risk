"""The HTTP API: score articles as layer 2 would, with the Jev student version it was started with.

    GET  /health            liveness, and which model is loaded
    GET  /v1/model          the model: registry version, run id, kind, threshold, snapshot, validation numbers, check
    POST /v1/score          one article -> score, keep decision, category probabilities, P(trade effect)
    POST /v1/score/batch    up to STUDENT_MAX_BATCH articles in one call
    POST /v1/predict        the same in Vertex AI's format ({"instances": [...]} -> {"predictions": [...]}): the
                            route every Model Registry version names, so a version could be deployed on Vertex AI

The model is downloaded at start-up from the URI deploy/gcp.sh sets (bundle.py), then checked against its check.json.

Interactive docs at /docs, the OpenAPI schema at /openapi.json. Every scoring call writes one structured log line
(event "score": articles, kept, mean score, latency, model run id), the numbers the README's monitoring section reads.
"""

import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from trade_risk_student_api import bundle, config
from trade_risk_student_api.model import Student

log = logging.getLogger("student_api")


class Article(BaseModel):
    """What the student reads: the fields layer 2's Jev is shown, without the date."""
    title: str = Field(min_length=1, max_length=1000, examples=["US raises tariffs on steel imports from China"])
    source: str | None = Field(None, max_length=300, examples=["reuters.com"])
    url: str | None = Field(None, max_length=3000, examples=["https://www.reuters.com/markets/us-raises-tariffs-steel-china-2026-11-12/"])
    locations: list[str] = Field(default_factory=list, max_length=50, examples=[["Washington, United States", "China"]])
    organizations: list[str] = Field(default_factory=list, max_length=50, examples=[["Commerce Department"]])


class Score(BaseModel):
    score: float = Field(description="mean of 1 - P(none) and P(trade effect), as layer 2's v2_mean")
    kept: bool = Field(description="score >= threshold: layer 2 would pass the article on")
    category: str = Field(description="the most likely of policy, disruption, none")
    p_policy: float
    p_disruption: float
    p_none: float
    trade_effect: float = Field(description="P(the story affects trade in goods)")


class ScoreOut(Score):
    threshold: float
    model_run_id: str


class Batch(BaseModel):
    articles: list[Article] = Field(min_length=1)


class BatchOut(BaseModel):
    model_run_id: str
    threshold: float
    results: list[Score]


class Instances(BaseModel):
    """Vertex AI's prediction request: the articles as `instances` (`parameters` is accepted and unused)."""
    instances: list[Article] = Field(min_length=1)
    parameters: dict | None = None


class Predictions(BaseModel):
    predictions: list[Score]


def _trace(request: Request) -> dict:
    """Cloud Run's trace header, so a log line links to its request in the Logs Explorer."""
    h = request.headers.get("x-cloud-trace-context", "")
    trace = h.split("/")[0]
    return {"logging.googleapis.com/trace": f"projects/{config.PROJECT}/traces/{trace}"} if trace else {}


def load() -> tuple[Student, dict | None]:
    """The model this process serves: the bundle at MODEL_URI downloaded into MODEL_DIR, or MODEL_DIR as it is."""
    fetched = None
    if config.MODEL_URI:
        t0 = time.perf_counter()
        fetched = bundle.fetch(config.MODEL_URI, Path(config.MODEL_DIR))
        fetched["ms"] = round((time.perf_counter() - t0) * 1000)
    return Student(config.MODEL_DIR), fetched


def create_app(student: Student | None = None) -> FastAPI:
    fetched = None
    if student is None:
        student, fetched = load()
    loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    app = FastAPI(title="Jev student API", version="0.1.0",
                  description="A small model trained to imitate layer 2 of Trade Risk Weekly (Jev, v2_mean): it scores "
                              "a news article the way layer 2 would. A learning exercise for AC215: production layer 2 "
                              "is Jev.")
    log.info("model loaded", extra={"fields": {"event": "start", "model_run_id": student.run_id,
                                               "model_version": config.MODEL_VERSION, "fetched": fetched,
                                               "threshold": student.threshold, "check": student.check}})

    def scored(request: Request, articles: list[Article]) -> list[dict]:
        if len(articles) > config.MAX_BATCH:
            raise HTTPException(422, f"at most {config.MAX_BATCH} articles per call")
        t0 = time.perf_counter()
        res = student.score_articles([a.model_dump() for a in articles])
        ms = (time.perf_counter() - t0) * 1000
        log.info("score", extra={"fields": {"event": "score", "path": request.url.path, "articles": len(res),
                                            "kept": sum(r["kept"] for r in res),
                                            "score_mean": sum(r["score"] for r in res) / len(res),
                                            "latency_ms": round(ms, 2), "model_run_id": student.run_id,
                                            **_trace(request)}})
        return res

    @app.get("/health")
    def health():
        return {"status": "ok", "model_run_id": student.run_id, "model_version": config.MODEL_VERSION,
                "kind": student.meta["kind"], "loaded_at": loaded_at}

    @app.get("/v1/model")
    def model_info():
        v = student.validation
        return {"registry": {"model": "jev-student", "version": config.MODEL_VERSION, "uri": config.MODEL_URI},
                "run_id": student.run_id, "kind": student.meta["kind"], "threshold": student.threshold,
                "budget": student.meta.get("budget"), "threshold_from": student.meta.get("threshold_from"),
                "snapshot": student.meta.get("snapshot"), "code_version": student.meta.get("code_version"),
                "text_version": student.meta.get("text_version"), "max_len": student.spec.get("max_len"),
                "base": student.spec.get("base"), "startup_check": student.check,
                "validation": None if v is None else {"weeks": v.get("weeks"), "budget": v["student"]["budget"],
                                                      "recall": v["student"]["recall"],
                                                      "recall_by_category": v["student"]["recall_by_category"],
                                                      "jev_recall": v["jev"]["recall"],
                                                      "keep_agreement_with_jev": v["agreement"]["keep_agreement_at_budget"]},
                "max_batch": config.MAX_BATCH, "loaded_at": loaded_at}

    @app.post("/v1/score", response_model=ScoreOut)
    def score(article: Article, request: Request):
        return {**scored(request, [article])[0], "threshold": student.threshold, "model_run_id": student.run_id}

    @app.post("/v1/score/batch", response_model=BatchOut)
    def score_batch(batch: Batch, request: Request):
        return {"model_run_id": student.run_id, "threshold": student.threshold, "results": scored(request, batch.articles)}

    @app.post(config.PREDICT_ROUTE, response_model=Predictions)
    def predict(body: Instances, request: Request):
        return {"predictions": scored(request, body.instances)}

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        ref = uuid.uuid4().hex[:12]
        log.error("unhandled error", exc_info=exc,
                  extra={"fields": {"event": "error", "path": request.url.path, "ref": ref, **_trace(request)}})
        return JSONResponse(status_code=500, content={"detail": "internal error", "ref": ref})

    return app
