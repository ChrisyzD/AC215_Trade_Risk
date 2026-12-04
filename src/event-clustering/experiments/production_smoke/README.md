# Docker integration checks

These checks use existing extraction cache and scratch outputs, with no provider client, credentials or network. Build the Extractor
service first; the replay image only adds integration helpers. Run from the repository root:

```bash
export CLUSTERING_TEST_WORK=/absolute/path/to/new-integration-work
mkdir -p "$CLUSTERING_TEST_WORK"
docker compose --profile events build event-extractor
docker compose --profile clustering-integration build clustering-replay
docker compose --profile clustering-integration run --rm --no-deps clustering-replay \
  --source-data /data --scratch /scratch/daily-data --day 20261012
docker compose --profile clustering-integration run --rm --no-deps --entrypoint python clustering-replay \
  /integration/check_frozen.py
export CLUSTERING_INPUT_DIR="$CLUSTERING_TEST_WORK/daily-data"
export CLUSTERING_RESULTS_DIR="$CLUSTERING_TEST_WORK/results"
export CLUSTERING_WORK_DIR="$CLUSTERING_TEST_WORK/work"
mkdir -p "$CLUSTERING_RESULTS_DIR" "$CLUSTERING_WORK_DIR"
docker compose --profile events run --rm --no-deps event-clustering job \
  --method bge-pretrained --day 20261012 --vector-cache /work/vectors
docker compose --profile events run --rm --no-deps event-clustering job \
  --method bge-pretrained --as-of 20261012 --allow-missing --vector-cache /work/vectors
```

The scratch data directory must not already exist. Expected extraction: 462 eligible articles, 395 ok + 67 no_events,
475 cached requests, 731 Policy mentions and new API cost $0. The unchanged baseline yields 190 clusters and complete assignments.
The sparse rolling check must record six missing dates and `complete_window=false`; it is not a continuous seven-day acceptance.
A missing day without explicit allowance must fail without changing the method's CURRENT pointer. `check_snapshot.py` can compare
snapshot membership mappings from inside the dev container. Frozen checks read hashes/row counts and extraction fields, never Test
label values. The input source mount and model cache are read-only.
