"""The official record of US trade measures from 2025-01-01 on: documents and measures, updated hourly.

This package is separate from the 2018-2024 registry and from its quarantine (README, "Official records"). It writes
only under its own folder (`paths.out_dir`), which must lie outside the registry's sealed data folder, so the
forecaster's training and evaluation never see a 2025 document.

- `pull`: network. Six sources into `<out>/raw/`, append-only where the source forgets (the CSMS feed keeps ~100
  messages, the White House feed pages back only so far).
- `build`: offline. `<out>/raw/` -> `documents.parquet`, `measures.parquet`, `measures.json` (what the API serves)
  and `manifest.json`, written last.

Rules only, no model: every row says which rule placed it.
"""
