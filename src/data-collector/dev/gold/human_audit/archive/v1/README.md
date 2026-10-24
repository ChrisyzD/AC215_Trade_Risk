# Human audit v1 (archived)

First labeling pass of the 140-article audit, 2026-10-23. It was stopped and restarted as v2 after the labeling
criteria were aligned with a teammate. Kept for reference only; v1 labels are not used in the v2 evaluation.

| Path | Content |
|---|---|
| `exports/human_audit_labels_20261023-182436.csv` | the final v1 export (42 of 140 labeled); no `audit_version` column. Two earlier snapshots (15 and 28 labeled) are listed in `MANIFEST.json` but kept local only, not in git |
| `calibration_blind_v1.csv` | the 10 labeled calibration articles |
| `html/` | the v1 labeling pages; they read browser storage key `human_audit:aa757cac202e` (local only, not in git) |
| `MANIFEST.json` | source path and sha256 of every archived file |

Labels made in Chrome after the last export (2026-10-23 18:24 UTC) exist only in that browser's storage. To save them,
open `html/index.html` from this folder in the same Chrome profile and click Export CSV, then copy the file into
`exports/` and add it to `MANIFEST.json`. v2 pages use a different storage key and never read or change v1 storage.
