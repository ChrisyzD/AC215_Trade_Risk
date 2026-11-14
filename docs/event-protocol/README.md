# Event evaluation protocol v1

The frozen partitions, leakage controls, blind reference input and shared contracts for the event extraction and
clustering experiments: the Full-LLM baseline vs a lightweight event encoder with selective LLM clustering.

| Document | Content |
|---|---|
| [EVENT_IDENTITY_GUIDELINES_v1.md](EVENT_IDENTITY_GUIDELINES_v1.md) | event mentions; SAME_EVENT / RELATED_EVENT / SAME_TOPIC / UNRELATED / UNCERTAIN; examples; open decisions |
| [CONTRACTS_v1.md](CONTRACTS_v1.md) | protocol tables, the blind reference-input allowlist, schemas for Tasks 2–7, output namespaces |
| [EVALUATION_PROTOCOL_v1.md](EVALUATION_PROTOCOL_v1.md) | populations and their limits, extraction, clustering, retrieval and cost metrics, freezing |

Code: `src/data-processor/src/trade_risk_processor/event_protocol/`. Tests: `src/data-processor/tests/test_event_protocol.py`.

## Current run

`data/dev/events/eval_protocol/runs/20261113T161932665333Z-6346d0/` (manifest SHA-256 `6f68736f...b9083f6f3`). Pin
this id; do not follow `CURRENT.json`.

| | Articles |
|---|---|
| L3 policy input (2026-10-12) | 531 |
| Eligible (full text, no open quality flag) | 477 |
| **Development**: 40 pilot + 3 strong-duplicate partners | **43** |
| **Locked evaluation** | **434** |
| Not in cohort | 54 |
| Historical (gold) articles | 1,034: 43 strict-chronological and 182 event-disjoint weak candidates (194 in either), 840 quarantined |

**Strong text duplicates** are the full-text runs' rule: 5-word shingles, Jaccard or containment ≥ 0.8, or identical
text. Within the L3 input there are 75 pairs (7 identical), which form 31 components covering 74 articles. Three
components touch the pilot and are wholly in development. No component crosses development and locked. The Task 1A
estimate of 104 pairs used a different tokenizer; the repository rule is used here.

## Commands (offline, no network, no model call)

Run in the dev image, with read-only code, as the published run was built:

```bash
docker run --rm --network none --entrypoint sh \
  -v "$PWD/src/data-processor:/repo/src/data-processor:ro" \
  -v "$PWD/src/data-collector/dev:/repo/src/data-collector/dev:ro" \
  -v trade-risk-dev-processor-venv:/opt/venv:ro -v "$PWD/data/dev:/data" \
  -e PYTHONPYCACHEPREFIX=/tmp/pyc -e PYTHONPATH=/repo/src/data-processor/src \
  trade-risk/data-processor:dev -c "python -m trade_risk_processor.event_protocol.cli verify"
```

| Command | Effect |
|---|---|
| `plan` | build every table in memory and print checks and statistics (writes nothing) |
| `build` | publish a new immutable run, or keep the selected one when the sources, settings and code are unchanged |
| `verify [--run-id ID]` | check a published run against its manifest and pins, and rebuild it byte for byte |
