"""``api``: run the server. ``api --check``: print what the server would serve, then exit."""

import argparse
import json

from trade_risk_api import config


def main() -> int:
    ap = argparse.ArgumentParser(prog="api", description="Trade Risk Weekly API server")
    ap.add_argument("--host", default=config.API_HOST)
    ap.add_argument("--port", type=int, default=config.API_PORT)
    ap.add_argument("--reload", action="store_true", default=config.API_RELOAD, help="restart on code changes")
    ap.add_argument("--check", action="store_true", help="load the seed, print a summary and exit")
    args = ap.parse_args()

    if args.check:
        from trade_risk_api.store import Store

        store = Store.from_jsonl(config.SEED_PATH)
        print(json.dumps({
            "seed_path": str(config.SEED_PATH),
            **store.counts(),
            "llm": "gemini" if config.gemini_backend() else "rules",
            "llm_backend": config.gemini_backend(),
            "llm_model": config.GEMINI_MODEL,
            "allowed_origins": config.ALLOWED_ORIGINS,
        }, indent=2))
        return 0

    import uvicorn

    # One worker on purpose: profiles live in process memory.
    uvicorn.run("trade_risk_api.api:create_app", factory=True, host=args.host, port=args.port, reload=args.reload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
