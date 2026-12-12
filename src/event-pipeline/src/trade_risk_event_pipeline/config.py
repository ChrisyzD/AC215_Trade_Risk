"""Settings, from the environment (EVENTS_*) with the arguments of the command line on top. Nothing is read at import."""

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

MIN_CADENCE_MIN = 15                    # the live path's batch interval: a tick cannot be useful more often
SCOPES = ("policy", "disruption")


def _csv(v: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in v.split(",") if x.strip())


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("data")                     # the host folder the live processor writes (PIPELINE_DATA_DIR)
    repo_dir: Path = Path(".")                        # where `docker compose` runs
    cadence_min: int = 60                             # grouping refresh interval: 60 (hourly, default) or 15
    stale_hours: float = 2.0                          # a live feed whose last run is older than this is not extracted
    max_unjudged: int = 0                             # articles layer 3 could not answer, tolerated in the day
    extract_scopes: tuple[str, ...] = ("policy",)     # event types to extract
    cluster_scopes: tuple[str, ...] = ("policy",)     # event types to cluster and publish (BGE is validated on policy)
    method: str = "bge-pretrained"
    live: bool = False                                # paid extraction requests; off: cached answers only
    max_cost_usd: float = 1.0                         # per extraction run (the extractor's own default)
    day_cap_usd: float = 6.0                          # per UTC day over all extraction runs (a ledger file per day)
    pipeline_start: str | None = None                 # first UTC day of operation; days before it may be missing
    keep_revisions: int = 8
    retries: int = 2                                  # extra attempts of a step that failed for a reason other than a refusal
    backoff_s: tuple[float, ...] = (10.0, 60.0)
    extract_timeout_s: int = 3600
    cluster_timeout_s: int = 1800
    publish_timeout_s: int = 600
    stories_file: str | None = None                   # story export the membership exporter joins to, relative to the data
                                                      # folder (e.g. live/stories.jsonl.gz); unset: no export step
    stories_from_live: bool = False                   # build that export each tick from the window's live/stories/<day>.jsonl,
                                                      # the files the API serves (the setting for the live deployment)
    gcs_uri: str | None = None                        # gs://bucket/prefix: copy each published revision there (off by default)
    event_store: bool = True                          # persistent events (event-store-v1) between clustering and publication
    accept_models: tuple[str, ...] = ()               # disruption: fallback models whose cached answers count (deepseek)
    alert_after_failures: int = 3
    services: dict = field(default_factory=lambda: {"extract": "event-extractor", "cluster": "event-clustering"})

    @property
    def state_dir(self) -> Path:
        return self.data_dir / "pipeline" / "events"

    @property
    def grouping_dir(self) -> Path:
        return self.data_dir / "grouping"

    def validate(self) -> "Settings":
        if self.cadence_min < MIN_CADENCE_MIN or self.cadence_min % MIN_CADENCE_MIN:
            raise ValueError(f"cadence must be a multiple of {MIN_CADENCE_MIN} minutes, got {self.cadence_min}")
        for name in ("extract_scopes", "cluster_scopes"):
            bad = set(getattr(self, name)) - set(SCOPES)
            if bad or not getattr(self, name):
                raise ValueError(f"{name}: expected a non-empty subset of {SCOPES}, got {getattr(self, name)}")
        if self.stories_from_live and self.stories_file:
            raise ValueError("set EVENTS_STORIES_FILE or EVENTS_STORIES_FROM_LIVE, not both")
        if self.gcs_uri and not self.gcs_uri.startswith("gs://"):
            raise ValueError(f"EVENTS_GCS_URI must start with gs://, got {self.gcs_uri!r}")
        if self.live and self.day_cap_usd <= 0:
            raise ValueError("live extraction needs a positive EVENTS_DAY_CAP_USD")
        if self.max_cost_usd > self.day_cap_usd and self.live:
            raise ValueError("EVENTS_MAX_COST_USD is above the day cap")
        return self


def from_env(env=None, **override) -> Settings:
    e = os.environ if env is None else env
    g = e.get
    s = Settings(
        data_dir=Path(g("PIPELINE_DATA_DIR", "data")), repo_dir=Path(g("EVENTS_REPO_DIR", ".")),
        cadence_min=int(g("EVENTS_CADENCE_MIN", "60")), stale_hours=float(g("EVENTS_STALE_HOURS", "2")),
        max_unjudged=int(g("EVENTS_MAX_UNJUDGED", "0")),
        extract_scopes=_csv(g("EVENTS_EXTRACT_SCOPES", "policy")), cluster_scopes=_csv(g("EVENTS_CLUSTER_SCOPES", "policy")),
        method=g("EVENTS_METHOD", "bge-pretrained"), live=g("EVENTS_LIVE", "0") == "1",
        max_cost_usd=float(g("EVENTS_MAX_COST_USD", "1.0")), day_cap_usd=float(g("EVENTS_DAY_CAP_USD", "6.0")),
        pipeline_start=g("EVENTS_PIPELINE_START") or None, keep_revisions=int(g("EVENTS_KEEP_REVISIONS", "8")),
        retries=int(g("EVENTS_RETRIES", "2")), stories_file=g("EVENTS_STORIES_FILE") or None,
        stories_from_live=g("EVENTS_STORIES_FROM_LIVE", "0") == "1",
        gcs_uri=(g("EVENTS_GCS_URI") or "").rstrip("/") or None, event_store=g("EVENTS_EVENT_STORE", "1") != "0", accept_models=_csv(g("EVENTS_ACCEPT_MODELS", "")))
    return replace(s, **{k: v for k, v in override.items() if v is not None}).validate()
