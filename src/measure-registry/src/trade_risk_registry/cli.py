"""registry CLI: fetch-fr (network, Federal Register) and build (offline)."""

import argparse
import json
import logging
from datetime import date
from pathlib import Path

from . import config, quarantine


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
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(levelname)s %(message)s")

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
