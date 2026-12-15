# The app on Kubernetes (`k8s/`)

The API and the web app run on the GKE Autopilot cluster `trade-risk` in `us-east4` (project `dulcet-record-511903-t2`).
Every merge to `milestone5` that passes CI is deployed there by [`.github/workflows/deploy.yml`](../../../.github/workflows/deploy.yml).

**Public URL: http://8.234.166.203/** (the reserved address `trade-risk-gke-web`; it stays the same across deploys)

```
internet ──► Service frontend-app (LoadBalancer, 8.234.166.203:80)
               └─► Deployment frontend-app (nginx: the built app; /api/* proxied)
                     └─► Service api-service (ClusterIP :8000)
                           └─► Deployment api-service (FastAPI)
                                 └─► /serving: gs://dulcet-record-511903-t2-serving (read-only Cloud Storage mount)
                                       ▲ every 2 minutes: live news, official record, forecasts, stored links, event grouping
                                 pipeline VM (src/deployment/vm: processor-live, official-live, forecast-live, events-tick)
```

## Live data

The live path stays on the pipeline VM, which has the disk, memory and budgets it was built with. Every 2 minutes a
systemd timer on the VM (`vm.sh publish`, [`../vm/publish.sh`](../vm/publish.sh)) copies what the VM's API serves to
the bucket `dulcet-record-511903-t2-serving`:

| Folder | Written by (on the VM) | Served at |
|---|---|---|
| `live/` | `processor-live`, after each 15-minute GDELT batch | `/v2/live`, `/v2/stories` |
| `official/` (`measures.json`, `manifest.json`) | `official-live`, hourly | `/v2/official`, `/v2/measures` |
| `forecasts/` | `forecast-live` | `/v2/track-record/news` |
| `links/lines/` | `forecast-live`'s linking step, only where `API_LINKS_JOB=1` (off by default; `docs/official-verification/PLAN_LINKS.md`) | wherever a storyline is linked to a measure; absent or empty: the rule linker links |
| `grouping/` (`CURRENT.json`, `revisions/`) | `events-tick`, the event pipeline (`vm.sh events`), hourly | the event cards of `/v2/stories`, `/v2/events/{id}/summary`, `/v2/live` (`grouping`) |

Each API pod mounts the bucket read-only at `/serving` (Cloud Storage FUSE, metadata cached 10 s) and reloads the
feed when `live/LATEST.json` or `grouping/CURRENT.json` changes (grouped in the background, the previous feed served
meanwhile) and the record when `official/manifest.json` changes, so a new batch reaches the
page within a few minutes, without a deploy. If the VM stops, the cluster keeps serving the last copy. With an empty
bucket the API serves the seed baked into its image.

| File | What it defines |
|---|---|
| `base/namespace.yaml` | the `trade-risk` namespace |
| `base/api.yaml` | the API: its service account, Deployment (2 replicas, readiness on `/ready`: ready once the live feed is read and grouped; liveness on `/health`; zero-downtime rolling updates, the serving bucket mounted at `/serving`) and an internal Service |
| `base/frontend.yaml` | the web app: Deployment (2 replicas, probes on `/healthz`) and the public LoadBalancer Service |
| `base/kustomization.yaml` | puts it all in the namespace; `k8s.sh deploy` sets the image tags of one commit |
| `k8s.sh` | every command a person or CI runs |

## Commands

```bash
src/deployment/k8s/k8s.sh cluster   # one time: enable GKE, create the Autopilot cluster, reserve the address
src/deployment/k8s/k8s.sh serving   # one time: the serving and verify buckets, and the API pods' access to them and to Vertex AI
src/deployment/vm/vm.sh publish     # one time: the VM's timer that copies the live data to the bucket
src/deployment/k8s/k8s.sh build     # build + push api-service and frontend-app tagged with the commit
src/deployment/k8s/k8s.sh deploy    # apply base/ with those images, wait for both rollouts
src/deployment/k8s/k8s.sh smoke     # curl the public URL: the web app, then the API through /api
src/deployment/k8s/k8s.sh status    # URL, deployments, services, pods and their nodes
src/deployment/k8s/k8s.sh logs api-service    # or frontend-app
src/deployment/k8s/k8s.sh undo      # both deployments back to their previous revision
TAG=<older sha> src/deployment/k8s/k8s.sh deploy   # or back to a given commit
src/deployment/k8s/k8s.sh creds     # point kubectl at the cluster (the other commands do this themselves)
src/deployment/k8s/k8s.sh ip        # the public URL, read from the frontend-app Service
src/deployment/k8s/k8s.sh revisions # each deployment's current revision, e.g. "api-service=12 frontend-app=9"
BEFORE="<revisions output>" src/deployment/k8s/k8s.sh undo   # roll back only what changed since (deploy.yml does this)
```

Prerequisites: `gcloud` logged in to an account with access to the project, `kubectl` and `gke-gcloud-auth-plugin`
(`gcloud components install gke-gcloud-auth-plugin`; the script finds it in gcloud's own `bin/`), Docker for `build`.
`DRY_RUN=1` prints the commands that change GCP or the cluster, and for `deploy` the rendered manifests, without
running them. `build` refuses uncommitted changes under `src/api-service` or `src/frontend-app`, so an image always
matches its tag, and reuses an image that is already pushed.

## Scaling by hand

```bash
src/deployment/k8s/k8s.sh scale api-service 5    # kubectl scale deployment/api-service --replicas=5, then waits
src/deployment/k8s/k8s.sh status                 # 5 api-service pods Running; the NODE column shows where
src/deployment/k8s/k8s.sh scale api-service 2    # back down; the extra pods terminate
```

Autopilot adds nodes when the new pods do not fit (the pods show `Pending` for a minute or two), and removes them once
they are idle. Both apps can scale freely: the web app is static, and the API's `/v2` routes, which the web app uses,
keep no state in a pod between requests: Check a report's runs, which the page polls, are in the verify bucket that
every API pod mounts, so a run started on one pod is read on any other. The older `/profiles` routes keep profiles in
each pod's memory, so with several replicas a profile is found only by the pod that created it. A deploy resets the
replica counts to those in `base/`.

## Credentials

- **CI** logs in through Workload Identity Federation (pool `github`, provider `github-actions`, which accepts only
  this repository's `refs/heads/milestone5`) as `trade-risk-deployer`, which holds `roles/container.developer` on the
  project (objects inside the cluster, not the cluster itself, IAM or RBAC) and `roles/artifactregistry.writer` on the
  `trade-risk` repository. No key is stored anywhere.
- **The API's pods** act as their Kubernetes service account `api-service`, granted roles directly through Workload
  Identity Federation for GKE (no Google service account, no key): `roles/storage.objectViewer` on the serving bucket,
  `roles/storage.objectUser` on the verify bucket (Check a report's runs, mounted at `/verify`)
  and `roles/aiplatform.user` on the project, for Gemini (reading a visitor's description) and the tuned relevance
  model (judging the news for them). Past `API_DAY_BUDGET_USD` ($1.50 a day per pod) the rule-based paths answer.
- **The web app's pods** have no GCP identity.
- **The VM** (`trade-risk-vm@`) may write the serving bucket (`roles/storage.objectAdmin` on it only).
- **Nodes** pull images as the project's default compute service account.

## Cost

Autopilot bills the pods' requests: 2 × (250m CPU, 512 MiB) for the API and 2 × (100m CPU, 128 MiB) for the web app,
plus the Cloud Storage FUSE sidecar in each API pod, the regional load balancer and the reserved address. Model calls
from visitors are capped at $1.50 per API pod per day. The cluster fee is covered by GKE's free tier for one
cluster. To stop paying after the course: `gcloud container clusters delete trade-risk --region=us-east4` and
`gcloud compute addresses delete trade-risk-gke-web --region=us-east4`; `vm.sh publish off` and
`gcloud storage rm -r gs://dulcet-record-511903-t2-serving gs://dulcet-record-511903-t2-verify`.
