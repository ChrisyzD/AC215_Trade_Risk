"""Explicit read-only roots for existing research artifacts; no file/data migration is implicit."""
import os
from pathlib import Path

REPO = Path(os.environ.get("TRADE_RISK_REPO_ROOT", Path(__file__).resolve().parents[4]))
# Recorded research runs, reports and caches live beside the research code (moved from event-clustering on 2026-12-03).
LEGACY_EXPERIMENTS = Path(os.environ.get("CLUSTERING_RESEARCH_ARTIFACTS", REPO / "src/event-clustering-model/experiments"))
