# Cluster output schema (`event-clustering-snapshot-v1`)

This is the file contract that backend and frontend readers consume. The field types, null counts and examples come from a real
Docker run: Policy, 2026-10-12, method `bge-pretrained`. That run has 731 mentions in 190 clusters (128 singletons, the largest
with 233 mentions) and `assignment_coverage` 1.0. The code that defines the contract is
[`snapshot.py`](../src/trade_risk_event_clustering/snapshot.py) and [`io.py`](../src/trade_risk_event_clustering/io.py).

## Layout and the CURRENT pointer

```text
<output-root>/<scope>/<method>/          scope: policy | disruption
  CURRENT.json                           {"run_id", "manifest_sha256"}
  runs/<run_id>/
    assignments.parquet                  one row per mention
    clusters.parquet                     one row per cluster
    inputs.parquet                       one row per day in the window
    manifest.json                        provenance, configuration, coverage, cost, output hashes
  attempts/<id>.json                     written by failed jobs only
```

Run folders are never modified after they are published. `CURRENT.json` is replaced atomically, and only after the new run
passes validation. A failed job writes an attempt record and leaves `CURRENT.json` as it was.

To read a snapshot:

1. Select a method by its folder, `<root>/<scope>/<method>/`. Switching methods never reruns inference.
2. Read `CURRENT.json`. Check that the sha256 of `runs/<run_id>/manifest.json` equals `manifest_sha256`.
3. Check each file's sha256 and row count against `manifest.outputs`.
4. Check `manifest.window.days`, `complete_window` and the `inputs.status` values before you display anything.
5. Join `assignments.cluster_id` to `clusters.cluster_id`. Each mention has exactly one cluster.

`trade_risk_event_clustering.io.current(folder)` performs steps 2 and 3. Python example:

```python
run, manifest = io.current(Path(root) / "policy" / "bge-pretrained")
clusters = pd.read_parquet(run / "clusters.parquet")
mentions = pd.read_parquet(run / "assignments.parquet")
view = mentions.merge(clusters, on="cluster_id", how="left", validate="many_to_one")
```

`CURRENT` selects the most recent successful publication, whatever its window. For example, a 7-day `--as-of` run made with
`--allow-missing` after a single-day run becomes `CURRENT`, even though six of its days are `missing` and it has
`complete_window=false`.

## Methods

`event-clustering methods` prints the method list as JSON. Every method writes the same tables and columns.

| `method` | `algorithm` | `model_version` | Status |
|---|---|---|---|
| `bge-pretrained` | `bge` | `bge-small-5c38ec7c-policy-v1` | configured, offline CPU |
| `full-llm` | `llm_batch` | `gemini-3.8-flash-batch-v1` | configured; needs `--cache`; a live run also needs `--live --budget` |
| `hybrid-pretrained` | `bge_cluster_hybrid` | `bge-small-5c38ec7c-gemini-v2b-v1` | configured; same rules as `full-llm` |
| `bge-finetuned`, `hybrid-finetuned` | | | unavailable: no fine-tuned checkpoint exists, and the job fails rather than substitute another model |

## `assignments.parquet`

There is one row per mention. The primary key is `mention_id`. Parquet declares every field nullable. The "Null" column shows
which fields actually contain nulls. The null counts for `event_date` and `effective_date` come from the reference run.

| Field | Type | Null | Meaning |
|---|---|---|---|
| `mention_id` | string | no | `<article_id>:m<NN>`, e.g. `00493270f6f765d5:m00`; stable across runs |
| `cluster_id` | string | no | Foreign key to `clusters.cluster_id`, e.g. `ev-ab3228a76893` |
| `event_key` | string | no | Always equal to `cluster_id` (an alias for the overlay naming) |
| `article_id` | string | no | Article id, 16 hex characters |
| `story_id` | string | possible | GDELT GKG record id, e.g. `20261012000000-38`; null when the source row has none |
| `day` | string | no | Input day, `YYYYMMDD` |
| `event_type` | string | no | The scope: `policy` or `disruption` |
| `title`, `source_name` | string | no | Article headline and publisher domain |
| `crawl_time` | string | no | ISO-8601 UTC, e.g. `2026-10-12T13:30:00Z` |
| `description` | string | no | Extractor's one-sentence event description; this is the text the method clusters |
| `evidence` | list\<string\> | no | Quoted article passages |
| `supporting_chunk_ids` | list\<string\> | no | `<article_id>:<NNN>` |
| `extraction_run`, `model`, `prompt_version` | string | no | Extraction provenance, e.g. `gemini-3.8-flash`, `extract-v2` |
| `content_sha256` | string | no | Hash of the extracted article content |
| `mention_index` | int64 | no | Position of the mention within its article, starting at 0 |
| `modality` | string | no | `actual`, `announced`, `planned` or `speculative` |
| `event_date` | string | yes (659/731) | Partial ISO date, e.g. `2026-10-09` or `2026-10` |
| `effective_date` | string | yes (706/731) | Partial ISO date, e.g. `2026-10-13` or `2027-01` |

## `clusters.parquet`

There is one row per cluster. The primary key is `cluster_id`. No field is null, and every list is sorted.

| Field | Type | Meaning |
|---|---|---|
| `cluster_id` | string | `"ev-" + sha256("\n".join(sorted(member_ids)))[:12]` |
| `n_mentions`, `n_articles` | int64 | Number of members, and number of distinct articles among them |
| `first_crawl_time`, `last_crawl_time` | string | Earliest and latest member `crawl_time` |
| `days` | list\<string\> | Distinct member days, `YYYYMMDD` |
| `representative_mention` | string | Earliest member, ordered by `crawl_time`, then `article_id`, `mention_index`, `mention_id` |
| `member_ids` | list\<string\> | The `mention_id`s of exactly the assignment rows that carry this `cluster_id` |

## `inputs.parquet`

There is one row per window day, in the order of `manifest.window.days`. Columns: `day` (string), `status`, `scope`,
`eligible_articles` (int64), `mentions` (int64), `article_status_json` (JSON string, e.g. `{"no_events": 67, "ok": 395}`) and
`provenance_json` (JSON string holding the pinned extraction, dataset and full-text run ids with their hashes).

`status` takes four values:
- `ok`;
- `empty`: a valid day with no mentions;
- `partial`: allowed only with `--accept-partial`;
- `missing`: allowed only with `--allow-missing`; such a row has 0 articles and `{}` statuses.

A window that is entirely missing is never published.

## Examples (2026-10-12 run)

```json
{"run_id": "20261203T220111291949Z-395588",
 "manifest_sha256": "1449a9e307f27ba5128164fdb555be149fc0a0cd048c1fa320f9c0d865e18e36"}
```

```json
{"cluster_id": "ev-1cac4f9431dd", "n_mentions": 2, "n_articles": 2,
 "first_crawl_time": "2026-10-12T13:30:00Z", "last_crawl_time": "2026-10-12T17:00:00Z", "days": ["20261012"],
 "representative_mention": "e2fba5db730fcdc1:m00", "member_ids": ["e2fba5db730fcdc1:m00", "e923fac78386b32d:m01"]}
```

```json
{"mention_id": "e2fba5db730fcdc1:m00", "cluster_id": "ev-1cac4f9431dd", "event_key": "ev-1cac4f9431dd",
 "article_id": "e2fba5db730fcdc1", "story_id": "20261012133000-1056", "day": "20261012", "event_type": "policy",
 "title": "Republicans face midterm backlash from workers squeezed out of jobs by Trump's tariffs",
 "source_name": "cbs2iowa.com", "crawl_time": "2026-10-12T13:30:00Z",
 "description": "Appliance manufacturer Vornado Air laid off over 70 factory workers in Wichita, Kansas, attributing the job cuts to higher prices for imported parts caused by Donald Trump's tariffs.",
 "evidence": ["“It’s a day to day battle,” said ..."], "supporting_chunk_ids": ["e2fba5db730fcdc1:004"],
 "extraction_run": "20261203T200033668528Z-3c38a9", "model": "gemini-3.8-flash", "prompt_version": "extract-v2",
 "content_sha256": "5720cdd6...", "mention_index": 0, "modality": "actual", "event_date": null, "effective_date": null}
```

Manifest fields that readers use:
- identity: `schema`, `run_id`, `created_at`;
- method: `method`, `algorithm`, `model_version`, `checkpoint`;
- window: `scope`, `window` (`start`, `end`, `days`, `window_days`), `complete_window`, `allow_missing`, `accept_partial`;
- results: `n_mentions`, `clusters`, `singleton_clusters`, `largest_cluster`, `assignment_coverage`;
- cost: `cost.new_api_usd`;
- files: `outputs` (`rows` and `sha256` of each file).

The manifest also records `inputs`, `config`, `algorithm_config`, `embedding`, `judge`, `runtime`, `seed`, `device`,
`source_sha256` and `git`.

## Not supported

- No cluster title, label or summary. Show the `description` or `title` of `representative_mention` instead.
- No confidence or similarity score, and no cluster-level `event_date`.
- Output is files only, with no API endpoint. Clustering is not incremental: every job reclusters its whole window.
- Fine-tuned methods are unavailable. LLM methods run only from an existing cache unless a live budget is given.
- The Disruption scope loads, but the bundled profiles were validated on Policy only.
- Continuous 7-day windows have not been tested on real data, because only 2026-10-12 is a complete day.

## Cluster ids across windows

A `cluster_id` is a hash of the exact member set:
- The same members always give the same id, in any run or method.
- A cluster that gains or loses a single mention when the window moves gets a new id, and the old id disappears.

So do not use cluster ids as persistent event ids, URLs or bookmarks. To follow an event across snapshots, match clusters by
shared `mention_id`s.

## Display cautions

- The untuned `bge-pretrained` baseline chains similar mentions, and on 2026-10-12 it produced one cluster of 233 mentions.
  Flag or hide clusters that are far larger than the rest.
- `evidence` quotes article text. Confirm display rights before showing it verbatim.
