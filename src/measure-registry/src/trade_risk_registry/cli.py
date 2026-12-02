"""registry CLI: fetch-fr (network, Federal Register) and build (offline) for the sealed 2018-2024 registry;
official-pull and official-build for the official record from 2025 on, which the quarantine does not cover."""

import argparse
import json
import logging
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path

from . import config, quarantine
from .official import sources as official_sources


def _official(a: argparse.Namespace) -> int:
    """official-pull (optionally --build, optionally --watch) and official-build. Never calls the quarantine: this
    record is outside it by design, and sources.out_dir keeps it out of the sealed data folder."""
    out = official_sources.out_dir(a.out, sealed=a.data_dir)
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
    ob = sub.add_parser("official-build", help="build documents and measures from <out>/raw/ (offline)")
    ob.add_argument("--out", type=Path, default=None, help=out_help)
    ob.add_argument("--as-of", type=lambda s: datetime.fromisoformat(s).replace(tzinfo=UTC)
                    if datetime.fromisoformat(s).tzinfo is None else datetime.fromisoformat(s), default=None,
                    help="point in time (ISO date or time, UTC): only what was published by then")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(levelname)s %(message)s")

    if a.cmd in ("official-pull", "official-build"):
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
