"""HTTP for the verify agent (v2/verify_runs.py): start a check, read it, and what today's cap still allows.

    GET  /v2/verify            is the checker available, today's runs and cost against the caps
    POST /v2/verify            {url | text [, title] | report_id [, force]} -> 202 {run, reused}
    GET  /v2/verify/{id}       the run as it stands: queued, running (steps so far), done (result) or failed (error)

A refusal (a bad link, text too short, the day's cap, too many runs, no model) is an HTTP error whose detail has a
`code` and a `message` written for the user.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from trade_risk_api.v2 import verify_runs

RUNNER: verify_runs.Runner | None = None        # made on first use; tests put their own here
_LOCK = threading.Lock()


class VerifyIn(BaseModel):
    url: str | None = Field(default=None, max_length=4000)
    text: str | None = Field(default=None, max_length=200_000)       # the runner refuses long text in words
    title: str | None = Field(default=None, max_length=600)
    report_id: str | None = Field(default=None, max_length=80)
    force: bool = False                                              # check again, though a recent answer is stored


def make(stories: Callable[[], object], record) -> APIRouter:
    """The routes, reading reports from the feed `stories()` serves and the record `record.get()` returns."""
    router = APIRouter(tags=["verify"])

    def find(report_id: str | None, url: str | None) -> dict | None:
        for r in getattr(stories(), "rows", []):
            if report_id and r.get("id") == report_id:
                return r
            if url and r.get("url") and verify_runs.normal_url(r["url"]) == url:
                return r
        return None

    def runner() -> verify_runs.Runner:
        global RUNNER
        with _LOCK:
            if RUNNER is None:
                RUNNER = verify_runs.Runner(find=find, record=record.get)
            return RUNNER

    @router.get("/verify")
    def verify_status() -> dict:
        return runner().status()

    @router.post("/verify", status_code=202)
    def verify_start(body: VerifyIn) -> dict:
        try:
            run, reused = runner().start(url=body.url, text=body.text, title=body.title, report_id=body.report_id,
                                         force=body.force)
        except verify_runs.Refused as e:
            raise HTTPException(e.status, {"code": e.code, "message": e.message}) from e
        return {"run": verify_runs.public(run), "reused": reused}

    @router.get("/verify/{run_id}")
    def verify_run(run_id: str) -> dict:
        run = runner().get(run_id)
        if run is None:
            raise HTTPException(404, {"code": "no_run", "message": "No such check."})
        return verify_runs.public(run)

    return router
