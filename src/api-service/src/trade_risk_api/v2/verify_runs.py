"""Verify runs as jobs (docs/official-verification/PLAN_VERIFY.md, step 5).

A check takes 5 to 60 seconds (a page fetch and a few model calls), so POST /v2/verify starts a run and returns its
id, and GET /v2/verify/{id} returns the run as it stands: queued, running (with the steps so far), done (with the
answer) or failed (with a code and a sentence for the user). A run is one JSON file under config.VERIFY_DIR/runs,
rewritten as it moves, so an answer can be opened again by its link and survives a restart.

The folder may be shared by several processes: the API's pods on Kubernetes mount one Cloud Storage bucket there, and
the page's next request for a run may reach a pod other than the one running it. So every file in it has one writer
and nothing is appended: a run's file is written only by the process running it (and, once that process is gone, by
whoever finds it stale); a run's key is an empty file of its own (keys/<key>/<time>-<id>); its cost is a file of its
own (ledger/<day>/<id>.json, agent/ledger.RunLedger). The daily cap and the reuse of a recent answer then hold across
the pods. The limits on runs at a time below are each process's own.

What keeps the cost bounded (the page is open to anyone):

- the daily cap, in USD and in runs, read from the ledger in the folder (agent/ledger.py), across all processes;
- at most config.VERIFY_WORKERS runs at a time and config.VERIFY_QUEUE waiting; more are refused, not queued;
- the same link or the same text asked again within config.VERIFY_REUSE_H hours gets the stored run (unless the
  user asks to check again);
- each run's own limits (verify.limits: turns, USD, seconds).

Where the report comes from: a report of our feed is used as stored (by its id, or when the link is one the feed
holds), with no fetch; another link is fetched once (agent/fetch.py); pasted text is used as given. What a run
stores: the link, or for a pasted text its title and length, the steps and the answer. A pasted text is held in
memory until its run has read it and is never written (decided 2026-12-07); a restart before then fails the run,
and the user pastes it again. Only its hash is kept, so the same text asked again still gets the stored answer.
Nothing about who asked.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from trade_risk_api import config
from trade_risk_api.agent import fetch, gemini
from trade_risk_api.agent.ledger import RunLedger
from trade_risk_api.v2 import official, verify

log = logging.getLogger(__name__)

TEXT_MIN, TEXT_MAX = 80, 20_000         # characters of pasted text
_ID = re.compile(r"^[0-9a-f]{12}$")
_KEY = re.compile(r"^[0-9a-f]{24}$")
_MARK = re.compile(r"^(\d{8}T\d{6})-([0-9a-f]{12})$")      # keys/<key>/<time>-<run id>
_MARK_TIME = "%Y%m%dT%H%M%S"
_TRACKING = re.compile(r"^(utm_\w+|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|cmpid|ocid)$", re.I)


class Refused(Exception):
    """A run that is not started: `code` for the page, `status` for HTTP."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def _now() -> datetime:
    return datetime.now(UTC)


def normal_url(url: str) -> str:
    """A link as it is compared: no fragment, no tracking parameters, lower-case host, no trailing slash."""
    p = urlsplit(url.strip())
    query = "&".join(q for q in p.query.split("&") if q and not _TRACKING.match(q.split("=")[0]))
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/", query, ""))


def key_of(kind: str, value: str) -> str:
    return hashlib.sha256(f"{kind}\n{value}".encode()).hexdigest()[:24]


class Store:
    """Runs on disk: runs/<id>.json; and keys/<key>/<time>-<id>, an empty file per run that says which link or text
    it checked, for the reuse of a recent answer. Each file has one writer (see the module's docstring)."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self._lock = threading.Lock()

    def _path(self, run_id: str) -> Path:
        return self.root / "runs" / f"{run_id}.json"

    def save(self, run: dict) -> None:
        p = self._path(run["id"])
        with self._lock:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(f".{uuid.uuid4().hex[:6]}.tmp")
            tmp.write_text(json.dumps(run, ensure_ascii=False, default=str), encoding="utf-8")
            os.replace(tmp, p)

    def load(self, run_id: str) -> dict | None:
        if not _ID.match(run_id or ""):
            return None
        p = self._path(run_id)
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def index(self, key: str, run_id: str) -> None:
        if not (_KEY.match(key) and _ID.match(run_id)):
            raise ValueError("not a run's key and id")
        folder = self.root / "keys" / key
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{_now().strftime(_MARK_TIME)}-{run_id}").touch()

    def recent(self, key: str, within: timedelta) -> dict | None:
        """The latest run for the same link or text that is done, or still on its way, and young enough."""
        folder = self.root / "keys" / key
        if not _KEY.match(key) or not folder.is_dir():
            return None
        found = []
        for p in folder.iterdir():
            m = _MARK.match(p.name)
            if m:
                at = datetime.strptime(m[1], _MARK_TIME).replace(tzinfo=UTC)
                if _now() - at <= within:
                    found.append((at, m[2]))
        for _, run_id in sorted(found, reverse=True):
            run = self.load(run_id)
            if run and run["status"] in ("queued", "running", "done"):
                return run
        return None


Finder = Callable[[str | None, str | None], dict | None]       # (report id, normalised link) -> a feed report


class Runner:
    def __init__(self, root: Path | str | None = None, find: Finder | None = None,
                 record: Callable[[], dict | None] | None = None, chat: verify.ChatMaker | None = None,
                 fetcher: Callable[[str], fetch.Page] = fetch.fetch, inline: bool = False) -> None:
        self.root = Path(root or config.VERIFY_DIR)
        self.store = Store(self.root)
        self.ledger = RunLedger(self.root / "ledger")
        self.find = find or (lambda report_id, url: None)
        self.record = record or official.RECORD.get
        self.chat, self.fetcher, self.inline = chat, fetcher, inline
        self._pool = ThreadPoolExecutor(max_workers=max(1, config.VERIFY_WORKERS), thread_name_prefix="verify")
        self._lock = threading.Lock()
        self._active: set[str] = set()
        self._texts: dict[str, str] = {}        # run id -> pasted text, until the run has read it; never on disk

    # ---- what the page asks

    def status(self) -> dict:
        day = self.ledger.day()
        ready = (self.chat is not None or gemini.available()) and self.record() is not None
        return {"available": ready, "model": config.VERIFY_MODEL,
                "today": {**day, "limit_usd": config.VERIFY_DAY_USD, "limit_runs": config.VERIFY_DAY_RUNS},
                "open": self.ledger.allows(config.VERIFY_DAY_USD, config.VERIFY_DAY_RUNS),
                "active": len(self._active), "reuse_hours": config.VERIFY_REUSE_H,
                "text_max": TEXT_MAX, "text_min": TEXT_MIN}

    def get(self, run_id: str) -> dict | None:
        run = self.store.load(run_id)
        # a run that no process has finished long after a run's time is up: its process stopped (a restart, or a pod
        # replaced by a deploy). Another process may be the one running it, so only the time says it is stale
        if run and run["status"] in ("queued", "running") and run["id"] not in self._active:
            started = datetime.fromisoformat(run.get("started_at") or run["created_at"])
            if _now() - started > timedelta(seconds=config.VERIFY_RUN_SECONDS + 120):
                run.update(status="failed", finished_at=_now().isoformat(timespec="seconds"),
                           error={"code": "interrupted", "message": "The check was interrupted. Start it again."})
                self.store.save(run)
        return run

    def start(self, url: str | None = None, text: str | None = None, title: str | None = None,
              report_id: str | None = None, force: bool = False) -> tuple[dict, bool]:
        """Start a run for a link, a pasted text or a report of our feed. Returns (the run, whether it is a stored
        one). Raises Refused when nothing is started."""
        url, text, title = (url or "").strip(), (text or "").strip(), (title or "").strip()[:300]
        if report_id:
            inp = {"kind": "report", "report_id": str(report_id)[:80]}
            key = key_of("report", inp["report_id"])
        elif url:
            try:
                fetch.check_url(url)
            except fetch.FetchError as e:
                raise Refused(e.code, e.message) from e
            inp = {"kind": "link", "url": url}
            key = key_of("link", normal_url(url))
        elif text:
            if len(text) < TEXT_MIN:
                raise Refused("too_short", f"Paste the article's text: at least {TEXT_MIN} characters.")
            if len(text) > TEXT_MAX:
                raise Refused("too_long", f"That is more than {TEXT_MAX:,} characters. Paste the article only.")
            inp = {"kind": "text", "title": title, "chars": len(text)}
            key = key_of("text", verify.norm(text))
        else:
            raise Refused("nothing", "Give a link or paste the report's text.")
        if not force:
            old = self.store.recent(key, timedelta(hours=config.VERIFY_REUSE_H))
            if old is not None:
                return old, True
        if self.record() is None:
            raise Refused("no_record", "The official record is not built yet.", 503)
        if self.chat is None and not gemini.available():
            raise Refused("no_model", "The checker's model is not configured on this server.", 503)
        if not self.ledger.allows(config.VERIFY_DAY_USD, config.VERIFY_DAY_RUNS):
            raise Refused("day_cap", "Today's checks are used up. Try again after midnight UTC.", 429)
        with self._lock:
            if len(self._active) >= config.VERIFY_WORKERS + config.VERIFY_QUEUE:
                raise Refused("busy", "Too many checks are running. Try again in a minute.", 429)
            run = {"id": uuid.uuid4().hex[:12], "status": "queued", "key": key, "input": inp,
                   "created_at": _now().isoformat(timespec="seconds"), "started_at": None, "finished_at": None,
                   "steps": [], "result": None, "error": None}
            self._active.add(run["id"])
            if inp["kind"] == "text":
                self._texts[run["id"]] = text
        self.store.save(run)
        self.store.index(key, run["id"])
        if self.inline:
            self._work(run["id"])
            return self.store.load(run["id"]), False
        self._pool.submit(self._work, run["id"])
        return run, False

    # ---- the work

    def _report(self, run: dict) -> verify.Report:
        inp = run["input"]
        if inp["kind"] == "report":
            r = self.find(inp["report_id"], None)
            if r is None:
                raise Refused("no_report", "That report is no longer in our feed. Paste its link instead.", 404)
            return verify.from_feed(r)
        if inp["kind"] == "link":
            r = self.find(None, normal_url(inp["url"]))
            if r is not None:
                return verify.from_feed(r)
            self._step(run, {"tool": "fetch", "label": "Fetched the page", "detail": urlsplit(inp["url"]).hostname,
                             "ok": True})
            try:
                page = self.fetcher(inp["url"])
            except fetch.FetchError as e:
                run["steps"][-1].update(ok=False, detail=e.message)
                raise Refused(e.code, e.message + " Paste the report's text instead.") from e
            run["steps"][-1]["detail"] = f"{page.source}: {page.title}"[:300]
            return verify.Report(title=page.title, text=page.text, url=page.url, source=page.source,
                                 seen=page.published, origin="link")
        with self._lock:
            text = self._texts.pop(run["id"], None)
        if text is None:
            raise Refused("text_gone", "The pasted text is not kept on the server. Paste it again.", 410)
        title = inp.get("title") or text.strip().splitlines()[0][:160]
        return verify.Report(title=title, text=text, origin="text")

    def _step(self, run: dict, step: dict) -> None:
        run["steps"].append({"turn": 0, "ms": 0, **step})
        self.store.save(run)

    def _work(self, run_id: str) -> None:
        run = self.store.load(run_id)
        usage: dict = {}
        try:
            run.update(status="running", started_at=_now().isoformat(timespec="seconds"))
            self.store.save(run)
            data = self.record()
            if data is None:
                raise Refused("no_record", "The official record is not built yet.", 503)
            report = self._report(run)
            result = verify.check(report, data, chat=self.chat, on_trail=lambda st: self._step(run, st))
            usage = (result.get("run") or {}).get("usage") or {}
            # the steps before the model's (the fetch) stay in front of the answer's own trail
            result["trail"] = [s for s in run["steps"] if s["tool"] == "fetch"] + result["trail"]
            run.update(status="done", result=result, steps=result["trail"])
        except Refused as e:
            run.update(status="failed", error={"code": e.code, "message": e.message})
        except Exception as e:
            log.exception("verify: run %s failed", run_id)
            run.update(status="failed", error={"code": "error", "message": "The check failed. Try again."},
                       debug=f"{type(e).__name__}: {e}"[:300])
        finally:
            run["finished_at"] = _now().isoformat(timespec="seconds")
            try:
                self.store.save(run)
                self.ledger.add(run_id, usage.get("usd", 0.0), usage.get("calls", 0), task="verify",
                                kind=run["input"]["kind"], status=run["status"])
            finally:
                with self._lock:
                    self._active.discard(run_id)
                    self._texts.pop(run_id, None)


def public(run: dict) -> dict:
    """A run as the page gets it: no pasted text (a run written before 2026-12-07 may still hold one)."""
    inp = {k: v for k, v in run["input"].items() if k != "text"}
    return {k: v for k, v in {**run, "input": inp}.items() if k not in ("key", "debug")}
