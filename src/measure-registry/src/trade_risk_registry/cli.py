"""registry CLI: fetch-fr (network, Federal Register) and build (offline) for the sealed 2018-2024 registry;
official-pull, official-build and official-read for the official record from 2025 on, which the quarantine does not
cover."""

import argparse
import json
import logging
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path

from . import config, quarantine
from .official import sources as official_sources


def _selection(a: argparse.Namespace, out: Path):
    """official-read's choice of documents, from its options; None: every document in scope."""
    only = set(a.only or [])
    instruments = {x.strip() for x in (a.instruments or "").split(",") if x.strip()}
    active: set[str] | None = None
    if a.active:
        built = json.loads((out / "measures.json").read_text(encoding="utf-8"))
        active = {d for m in built["measures"] if m["status"] != "ended" for d in m["doc_ids"]}
    since = a.since.isoformat() if a.since else None
    if not (only or instruments or active is not None or since or a.one_per_act):
        return None

    def keep(row: dict) -> bool:
        if only and row["doc_id"] not in only:
            return False
        if instruments and row.get("instrument") not in instruments:
            return False
        if active is not None and row["doc_id"] not in active:
            return False
        if since and (row.get("available_at") or "") < since:
            return False
        # one printing per act: a White House post (it carries the annexes) rather than its Federal Register printing
        return not (a.one_per_act and row["source"] != "white_house"
                    and any(t.startswith("wh:") for t in row.get("same_as") or []))
    return keep


def _read(out: Path, a: argparse.Namespace) -> int:
    """official-read: price (--dry-run), seed the cache from another one (--seed-from), or read under a cap."""
    from .official import readings
    if a.seed_from:
        print(json.dumps(readings.seed(readings.Store(out), a.seed_from)))
        return 0
    if not a.dry_run and a.cap is None and a.daily_cap is None:
        raise SystemExit("official-read calls a paid model: give --cap USD (this run), --daily-cap USD, or --dry-run")
    report = readings.run(out, a.cap, a.daily_cap, _selection(a, out), workers=a.workers, dry_run=a.dry_run,
                          retry_failed=a.retry_failed)
    print(json.dumps(report, indent=1, default=str))
    return 0


def _official(a: argparse.Namespace) -> int:
    """official-pull (optionally --build, optionally --watch), official-build and official-read. Never calls the
    quarantine: this record is outside it by design, and sources.out_dir keeps it out of the sealed data folder."""
    out = official_sources.out_dir(a.out, sealed=a.data_dir)
    if a.cmd == "official-read":
        return _read(out, a)
    if a.cmd == "official-build":
        from .official.build import build
        m = build(out, as_of=a.as_of)
        print(json.dumps(m["counts"], indent=1, default=str))
        return 0
    from .official.pull import pull
    only = [s.strip() for s in a.sources.split(",") if s.strip()]
    unknown = set(only) - set(official_sources.ALL_SOURCES)
    if unknown:
        raise SystemExit(f"unknown sources: {', '.join(sorted(unknown))}")
    while True:
        started = time.monotonic()
        report = pull(out, a.since, only, texts=not a.no_text)
        line = {"pulled": report["finished_at"], "errors": report["errors"],
                **{k: v for k, v in report["sources"].items() if "error" in v or k in ("fr", "csms", "white_house")}}
        if a.read_daily_cap:
            try:        # the documents not read yet, newest first, within the day's cap; the build merges them
                from .official import readings
                r = readings.run(out, daily_cap=a.read_daily_cap)
                line["read"] = {k: r.get(k) for k in ("documents", "read", "usd", "parts_failed", "parts_refused")}
            except Exception as e:  # noqa: BLE001 (no credentials, no client library: the record is built without)
                logging.exception("official-read failed")
                line["read_error"] = f"{type(e).__name__}: {e}"
        if a.build:
            try:
                from .official.build import build
                line["built"] = build(out)["counts"]
            except Exception as e:  # noqa: BLE001 (a bad build keeps the last good tables; the next hour tries again)
                logging.exception("official-build failed")
                line["build_error"] = f"{type(e).__name__}: {e}"
        print(json.dumps(line, default=str), flush=True)
        if not a.watch:
            return 1 if report["errors"] or "build_error" in line else 0
        time.sleep(max(60.0, a.watch - (time.monotonic() - started)))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="registry", description=__doc__)
    p.add_argument("--data-dir", type=Path, default=config.DATA_DIR,
                   help="defaults to $REGISTRY_DATA_DIR or ./data")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch-fr", help="fetch USTR documents from the Federal Register API into raw/fr/")
    f.add_argument("--start", type=date.fromisoformat, default=config.DEFAULT_START)
    f.add_argument("--end", type=date.fromisoformat, default=config.DEFAULT_END)
    f.add_argument("--no-text", action="store_true", help="skip the document bodies")
    f.add_argument("--refresh-text", action="store_true", help="fetch bodies again even if stored")
    ad = sub.add_parser("fetch-adcvd", help="fetch ITC and Commerce AD/CVD notices into raw/adcvd/")
    ad.add_argument("--start", type=date.fromisoformat, default=config.DEFAULT_START)
    ad.add_argument("--end", type=date.fromisoformat, default=config.DEFAULT_END)
    ad.add_argument("--no-text", action="store_true", help="skip the ITC notice bodies")
    ab = sub.add_parser("build-adcvd", help="build AD/CVD candidates and stage events from raw/adcvd/ (offline)")
    ab.add_argument("--out", type=Path, default=None, help="defaults to <data-dir>/registry_adcvd")
    b = sub.add_parser("build", help="build the registry tables from raw/fr/ (offline)")
    b.add_argument("--out", type=Path, default=None, help="defaults to <data-dir>/registry")
    out_help = "the official folder; defaults to $OFFICIAL_DIR, else <repo>/data/official (never inside --data-dir)"
    op = sub.add_parser("official-pull", help="fetch the official US trade record from 2025 on into <out>/raw/ "
                                              "(network; outside the 2025 quarantine)")
    op.add_argument("--out", type=Path, default=None, help=out_help)
    op.add_argument("--since", type=date.fromisoformat, default=official_sources.SINCE,
                    help="first publication day to fetch (default 2025-01-01)")
    op.add_argument("--sources", default=",".join(official_sources.ALL_SOURCES),
                    help=f"comma-separated, from {', '.join(official_sources.ALL_SOURCES)}")
    op.add_argument("--no-text", action="store_true", help="skip the Federal Register document bodies")
    op.add_argument("--build", action="store_true", help="rebuild the tables after each pull")
    op.add_argument("--watch", type=int, default=0, metavar="SECONDS",
                    help="pull again every SECONDS (e.g. 3600), until stopped")
    op.add_argument("--read-daily-cap", type=float, default=0.0, metavar="USD",
                    help="after each pull, have a model read the documents not read yet, at most USD a UTC day "
                         "(official-read; needs Vertex AI credentials and google-genai). Off by default")
    ob = sub.add_parser("official-build", help="build documents and measures from <out>/raw/ (offline)")
    ob.add_argument("--out", type=Path, default=None, help=out_help)
    ob.add_argument("--as-of", type=lambda s: datetime.fromisoformat(s).replace(tzinfo=UTC)
                    if datetime.fromisoformat(s).tzinfo is None else datetime.fromisoformat(s), default=None,
                    help="point in time (ISO date or time, UTC): only what was published by then")
    rd = sub.add_parser("official-read", help="have a model read the documents in scope that <out>/readings/ holds "
                                              "no reading of (network, Vertex AI; paid: needs a cap)")
    rd.add_argument("--out", type=Path, default=None, help=out_help)
    rd.add_argument("--cap", type=float, default=None, metavar="USD", help="the most this run may spend")
    rd.add_argument("--daily-cap", type=float, default=None, metavar="USD",
                    help="the most the ledger may show for the UTC day, this run included")
    rd.add_argument("--dry-run", action="store_true", help="count and price the documents to read; call nothing")
    rd.add_argument("--seed-from", type=Path, default=None, metavar="DIR",
                    help="copy the cached reading-v4 answers of another cache (the pilot's) into this one; no call")
    rd.add_argument("--only", nargs="*", help="these document ids only")
    rd.add_argument("--instruments", default=None, help="comma-separated, e.g. s232,s301,ieepa")
    rd.add_argument("--active", action="store_true", help="only documents of a measure not ended (last build)")
    rd.add_argument("--since", type=date.fromisoformat, default=None, help="only documents public from this day on")
    rd.add_argument("--one-per-act", action="store_true",
                    help="of a White House post and its Federal Register printing, the post only")
    rd.add_argument("--workers", type=int, default=4, help="calls at a time, at most 4")
    rd.add_argument("--retry-failed", action="store_true", help="read again the parts whose calls failed twice")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(levelname)s %(message)s")

    if a.cmd in ("official-pull", "official-build", "official-read"):
        sys.exit(_official(a))
    if a.cmd == "fetch-fr":
        quarantine.check_window(a.start, a.end)   # before any import that touches the network
        from .fetch import fetch_fr
        print(json.dumps(fetch_fr(a.start, a.end, a.data_dir, texts=not a.no_text, refresh_texts=a.refresh_text),
                         indent=1))
    elif a.cmd == "fetch-adcvd":
        quarantine.check_window(a.start, a.end)
        from .adcvd_fetch import fetch_adcvd
        print(json.dumps(fetch_adcvd(a.start, a.end, a.data_dir, texts=not a.no_text), indent=1))
    elif a.cmd == "build-adcvd":
        from .adcvd import build_adcvd
        print(json.dumps(build_adcvd(a.data_dir, a.out)["counts"], indent=1, default=str))
    elif a.cmd == "build":
        from .build import build
        m = build(a.data_dir, a.out)
        print(json.dumps(m["counts"], indent=1, default=str))


if __name__ == "__main__":
    main()
