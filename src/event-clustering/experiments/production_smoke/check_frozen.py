"""Read-only frozen-data contract/hash check inside the Extractor integration container; no label values are read."""

import json

from trade_risk_event_extractor import config, runs, unified


def main():
    events = config.DATA_DIR / "events"
    run, _ = runs.current(events / "identity_v2/mentions")
    report = unified.check_frozen(run, events)
    if not report["ok"]:
        raise ValueError("frozen mention compatibility check failed")
    checked = 0
    exports = events / "identity_v2/reference/v2/exports"
    for pointer in sorted(exports.rglob("CURRENT.json")):
        d, m = runs.current(pointer.parent)
        runs.check(d, m)  # byte hashes and Parquet row counts only, including sealed exports
        checked += 1
    print(json.dumps({"frozen_policy_mentions": report["frozen_mentions"], "compatible": True,
                      "reference_exports_hash_checked": checked}, indent=2))


if __name__ == "__main__":
    main()
