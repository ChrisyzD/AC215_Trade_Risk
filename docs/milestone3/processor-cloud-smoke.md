# Processor cloud smoke run (Cloud Run Job)

A bounded, manually triggered run of the processor in GCP: one whole UTC day of the collector's clean batches, read
from GCS, through layer 1 and layer 2's `--plan`, with the outputs written create-only to an execution-scoped pilot
prefix. It shows the processor runs in the cloud on the collector's data and that the run is reproducible. It is
**not** a production processor pipeline: nothing schedules it, nothing triggers it after collection, and it writes no
production path.

## What is automated and what is not

| Stage | Where it runs | How it starts |
|---|---|---|
| GDELT collection (`raw/gkg/`, `clean/gkg/`) | Cloud Run Job `trade-risk-collector`, us-east4 | **Automatic**: Cloud Scheduler `trade-risk-collector-every-15m` (`*/15 * * * *` UTC) |
| Layer 1 (rules) | Cloud Run Job `trade-risk-processor-smoke`, us-east4 | **Manual**: `gcloud run jobs execute` |
| Layer 2 `--plan` (counts the Jev calls a run would make; calls nothing) | same Job | **Manual**, same execution |
| Layer 2 Jev inference, layer 3 (full text, Gemini) | Local / Docker only (e.g. the 20261012 pilot) | Manual; **not run in the cloud** |
| Event extraction and clustering | Local development (PR #24) | Experimental |

## Paths: production vs. execution-scoped pilot outputs

The Job reads production inputs and never writes production paths.

```
reads   gs://trade-risk-data/clean/gkg/<YYYYMMDDHHMMSS>.parquet          96 batches of the day (collector output)
writes  gs://trade-risk-data/pilot/ms3-smoke/<execution_id>/provenance.json
        gs://trade-risk-data/pilot/ms3-smoke/<execution_id>/processed/layer1/<day>/CURRENT.json
        gs://trade-risk-data/pilot/ms3-smoke/<execution_id>/processed/layer1/<day>/runs/<run_id>/articles.parquet
        gs://trade-risk-data/pilot/ms3-smoke/<execution_id>/processed/layer1/<day>/runs/<run_id>/manifest.json
```

`processed/...` above is the processor's own run layout (`runs.py`), nested under the execution's prefix. Production
`raw/`, `clean/`, `processed/` and `ops/` are not written: the wrapper refuses an output prefix that starts with one of
them, and the runtime account can create objects only under `pilot/ms3-smoke/`. Each execution has its own prefix
(`CLOUD_RUN_EXECUTION`), so its `CURRENT.json` selects that execution's run only; there is no shared selection across
executions.

## How it works

- **Image**: the processor's existing pipeline image, pinned by digest:
  `us-central1-docker.pkg.dev/dulcet-record-511903-t2/trade-risk-ml/data-processor@sha256:bc0900877b0107724b57d5e4a87ffa8fac6bfdf23f96db763359ffa3d41034a8`
  (tag `5c1e882`, built by `deploy/gcp.sh build`). It has the processor CLI, its runtime dependencies and
  `google-cloud-storage`. Its processor code is that of `milestone3`; no new image was built.
- **Wrapper**: [`src/data-processor/deploy/cloud_smoke.py`](../../src/data-processor/deploy/cloud_smoke.py), embedded
  verbatim in the Job's args (`python -c <script>`); `tests/test_cloud_smoke.py` fails if the two differ. It
  1. downloads the day's batches to the container's local disk, pinning each object's generation and checking its MD5;
  2. runs the unchanged `processor layer1 <day>000000 <day>234500` and `processor layer2 ... --plan` on local disk
     (`runs.py` relies on `os.replace` being atomic, which a GCS FUSE mount does not give);
  3. uploads what the processor wrote, run files before `CURRENT.json`, every object with `if_generation_match=0`;
  4. writes `provenance.json`: each input's key, generation, MD5 and size, the commands, their exit codes and results,
     each output's key, generation and MD5;
  5. exits with the processor's exit code; an upload failure raises, so the execution fails.
- **Job spec**: [`src/data-processor/deploy/processor-smoke-job.yaml`](../../src/data-processor/deploy/processor-smoke-job.yaml),
  the exact spec deployed (JSON, which `gcloud run jobs replace` reads as YAML): 1 task, parallelism 1,
  `maxRetries: 0`, 900 s timeout, 2 vCPU / 4 GiB, env `PROCESSOR_DATA_DIR=/data`, `SMOKE_DAY=20261116`,
  `SMOKE_LAYER2_PLAN=1`, `SMOKE_BUCKET=trade-risk-data`. No secrets: the Job has no Jev key and no Gemini key.
- **Sizing**: a day's inputs are ~520 MiB; the processor peaked at 1.56 GiB in a local run of a comparable day, and
  Cloud Run's file system is in memory, so ~2.1 GiB of 4 GiB.

## Runtime service account (least privilege)

`trade-risk-processor-smoke@dulcet-record-511903-t2.iam.gserviceaccount.com`: no project-level roles, no
user-managed keys, two conditional bindings on `gs://trade-risk-data` (uniform bucket-level access):

| Role | Condition | Gives |
|---|---|---|
| `roles/storage.objectViewer` | `resource.name.startsWith("projects/_/buckets/trade-risk-data/objects/clean/gkg/")` | read the clean batches |
| `roles/storage.objectCreator` | `resource.name.startsWith("projects/_/buckets/trade-risk-data/objects/pilot/ms3-smoke/")` | create objects there; no read, no delete, so no overwrite |

The wrapper never lists objects (it fetches each batch by name), so it needs no list permission; an object-prefix
condition does not grant bucket listing. The image is pulled by the Cloud Run service agent, not by this account.

## Deploy, run, verify

From the repo root, as a project owner. One-time setup (done on 2026-11-19):

```bash
P=dulcet-record-511903-t2
SA=trade-risk-processor-smoke@$P.iam.gserviceaccount.com
gcloud iam service-accounts create trade-risk-processor-smoke --project $P \
  --display-name="MS3 processor smoke Job runtime (reads clean/gkg, creates pilot/ms3-smoke only)"
gcloud storage buckets add-iam-policy-binding gs://trade-risk-data --member="serviceAccount:$SA" \
  --role=roles/storage.objectViewer \
  --condition='expression=resource.name.startsWith("projects/_/buckets/trade-risk-data/objects/clean/gkg/"),title=smoke-read-clean-gkg,description=processor smoke reads collector clean batches only'
gcloud storage buckets add-iam-policy-binding gs://trade-risk-data --member="serviceAccount:$SA" \
  --role=roles/storage.objectCreator \
  --condition='expression=resource.name.startsWith("projects/_/buckets/trade-risk-data/objects/pilot/ms3-smoke/"),title=smoke-create-pilot,description=processor smoke creates objects under pilot/ms3-smoke only'
gcloud run jobs replace src/data-processor/deploy/processor-smoke-job.yaml --project $P --region us-east4
```

Run (each execution is billed; see Cost):

```bash
gcloud run jobs execute trade-risk-processor-smoke --project $P --region us-east4 --wait
# another whole day (a Monday: layer 1 reads the week from Monday to the day):
#   gcloud run jobs execute ... --update-env-vars SMOKE_DAY=<YYYYMMDD>
```

Verify:

```bash
E=<execution id printed by execute>
gcloud run jobs executions describe $E --project $P --region us-east4     # succeededCount 1, image digest
gcloud logging read "resource.type=\"cloud_run_job\" AND labels.\"run.googleapis.com/execution_name\"=\"$E\"" \
  --project $P --order=asc --format='value(textPayload)'                  # inputs: 96 ..., kept, provenance URI
gcloud storage ls -r gs://trade-risk-data/pilot/ms3-smoke/$E/
gcloud storage cat gs://trade-risk-data/pilot/ms3-smoke/$E/provenance.json
```

Then check that `articles.parquet`'s SHA-256 equals the manifest's `outputs`, and that `CURRENT.json`'s
`manifest_sha256` is the SHA-256 of `manifest.json`.

## Evidence (2026-11-19, day 20261116)

Two executions of the same Job generation, same inputs, same image. Files: [processor-smoke-evidence/](processor-smoke-evidence/)
(both executions' `provenance.json`, `manifest.json` and `CURRENT.json`, and `summary.json`).

| | B: `trade-risk-processor-smoke-wlwrh` | C: `trade-risk-processor-smoke-fjzwb` |
|---|---|---|
| Status | succeeded 1, failed 0, retried 0 | succeeded 1, failed 0, retried 0 |
| Task duration | 115.1 s | 122.5 s |
| Inputs | 96 of 96 batches, 545,713,583 bytes, none missing | same objects (generation, MD5, size) |
| Layer 1 | 96,610 rows → 60,907 new stories → 9,309 kept (84.3 s) | same (85.3 s) |
| Layer 2 `--plan` | 9,309 calls, 24,408,198 tokens, $0.85 estimated; **not called** | same |
| Run | `20261119T025721977717Z-f1db2c` | `20261119T030107353641Z-2cf1f8` |
| `articles.parquet` SHA-256 | `2b7052c9c94365ac3dd0402bffa55143306f4313677bada42117f4f2e63bf1ea` | **identical** |
| Manifest vs. B | | differs only in `run_id` and `created_at` |

Both: image `sha256:1eb79143c120…` (the linux/amd64 manifest of the pinned index), code version `5c1e882`, layer-1
method `mine_vocab_x` / `abb84651834f` / `24bed135eb3b`, input fingerprint `1da6ff1c5c6a73c6`. Each provenance
input matched the live object's generation, MD5 and size; each output's generation and MD5 matched the object in GCS;
`CURRENT.json` matched its manifest. No Jev or Gemini call was made: the Job has no key or secret, the runtime account
has no Vertex AI role, layer 3 is not run, and the logs have no client lines.

The same wrapper run offline on the local 20261012 batches reproduced that day's existing local layer-1 run byte for
byte (same `articles.parquet` SHA-256).

## Cost

Cloud Run (us-east4): ~2 min per execution at 2 vCPU / 4 GiB is about $0.006 at list price (often inside the free
tier). GCS: 96 reads per execution, ~42 MiB of outputs per execution (about $0.001 per month). Pulling the image
(~190 MiB) from us-central1 costs under $0.01. The two executions above cost under $0.03 in total, including downloading the
outputs for checking. Layer 2 for real would add ~$0.85 per day (Jev), and layer 3 ~$9 per day at the `quality`
profile; neither is part of this Job.

## Rollback

Nothing in production depends on the Job. To remove it (not done; each step changes GCP):

```bash
gcloud run jobs delete trade-risk-processor-smoke --project $P --region us-east4
gcloud storage buckets remove-iam-policy-binding gs://trade-risk-data --member="serviceAccount:$SA" \
  --role=roles/storage.objectCreator --all
gcloud storage buckets remove-iam-policy-binding gs://trade-risk-data --member="serviceAccount:$SA" \
  --role=roles/storage.objectViewer --all
gcloud iam service-accounts delete $SA --project $P
# pilot outputs, only when no longer needed as evidence (the runtime account cannot delete them):
#   gcloud storage rm -r gs://trade-risk-data/pilot/ms3-smoke/<execution_id>/
```

## Limits and next steps

- Manually triggered; no Scheduler, no trigger after collection. A production processor Job would need a shared,
  generation-checked `CURRENT.json` and Jev cache across executions (as in the earlier `processor-job` design), a
  secret for the Jev key, and a cost cap before any scheduling.
- Layer 2 inference and layer 3 have not run in the cloud.
- The bucket has no object versioning or retention policy; immutability is by create-only writes.
- Denial of object listing for the runtime account was not tested directly (the deployer cannot impersonate it);
  it follows from the bindings above.
- The collector's deployed image (`60a2cd8`) predates its JSONL run records, so `ops/collector/runs/` does not exist
  in the bucket.
