# The app on Kubernetes (`k8s/`)

The API and the web app run on the GKE Autopilot cluster `trade-risk` in `us-east4` (project `dulcet-record-511903-t2`).
Every merge to `milestone5` that passes CI is deployed there by [`.github/workflows/deploy.yml`](../../../.github/workflows/deploy.yml).

**Public URL: http://8.234.166.203/** (the reserved address `trade-risk-gke-web`; it stays the same across deploys)

```
internet ──► Service frontend-app (LoadBalancer, 8.234.166.203:80)
               └─► Deployment frontend-app (nginx: the built app; /api/* proxied)
                     └─► Service api-service (ClusterIP :8000)
                           └─► Deployment api-service (FastAPI, the committed seed)
```

| File | What it defines |
|---|---|
| `base/namespace.yaml` | the `trade-risk` namespace |
| `base/api.yaml` | the API: Deployment (2 replicas, readiness and liveness on `/health`, zero-downtime rolling updates) and an internal Service |
| `base/frontend.yaml` | the web app: Deployment (2 replicas, probes on `/healthz`) and the public LoadBalancer Service |
| `base/kustomization.yaml` | puts it all in the namespace; `k8s.sh deploy` sets the image tags of one commit |
| `k8s.sh` | every command a person or CI runs |

## Commands

```bash
src/deployment/k8s/k8s.sh cluster   # one time: enable GKE, create the Autopilot cluster, reserve the address
src/deployment/k8s/k8s.sh build     # build + push api-service and frontend-app tagged with the commit
src/deployment/k8s/k8s.sh deploy    # apply base/ with those images, wait for both rollouts
src/deployment/k8s/k8s.sh smoke     # curl the public URL: the web app, then the API through /api
src/deployment/k8s/k8s.sh status    # URL, deployments, services, pods and their nodes
src/deployment/k8s/k8s.sh logs api-service    # or frontend-app
src/deployment/k8s/k8s.sh undo      # both deployments back to their previous revision
TAG=<older sha> src/deployment/k8s/k8s.sh deploy   # or back to a given commit
```

Prerequisites: `gcloud` logged in to an account with access to the project, `kubectl` and `gke-gcloud-auth-plugin`
(`gcloud components install gke-gcloud-auth-plugin`; the script finds it in gcloud's own `bin/`), Docker for `build`.
`DRY_RUN=1` prints the commands that change GCP or the cluster, and for `deploy` the rendered manifests, without
running them. `build` refuses uncommitted changes under `src/api-service` or `src/frontend-app`, so an image always
matches its tag, and reuses an image that is already pushed.

## Scaling by hand

```bash
src/deployment/k8s/k8s.sh scale api-service 5    # kubectl scale deployment/api-service --replicas=5, then waits
src/deployment/k8s/k8s.sh status                 # 5 api-service pods Running, spread over the nodes
src/deployment/k8s/k8s.sh scale api-service 2    # back down; the extra pods terminate
```

Autopilot adds nodes when the new pods do not fit (the pods show `Pending` for a minute or two), and removes them once
they are idle. Both apps can scale freely: the web app is static, and the API's `/v2` routes, which the web app uses,
keep no state between requests. The older `/profiles` routes keep profiles in each pod's memory, so with several
replicas a profile is found only by the pod that created it. A deploy resets the replica counts to those in `base/`.

## Credentials

- **CI** logs in through Workload Identity Federation (pool `github`, provider `github-actions`, which accepts only
  this repository's `refs/heads/milestone5`) as `trade-risk-deployer`, which holds `roles/container.developer` on the
  project (objects inside the cluster, not the cluster itself, IAM or RBAC) and `roles/artifactregistry.writer` on the
  `trade-risk` repository. No key is stored anywhere.
- **The pods** have no GCP identity. The API serves the seed baked into its image and makes no model calls
  (`API_DAY_BUDGET_USD=0`), as the Cloud Run service does; the live feed and Gemini run on the pipeline VM (`../vm/`).
- **Nodes** pull images as the project's default compute service account.

## Cost

Autopilot bills the pods' requests: 2 × (250m CPU, 512 MiB) for the API and 2 × (100m CPU, 128 MiB) for the web app,
plus the regional load balancer and the reserved address. The cluster fee is covered by GKE's free tier for one
cluster. To stop paying after the course: `gcloud container clusters delete trade-risk --region=us-east4` and
`gcloud compute addresses delete trade-risk-gke-web --region=us-east4`.
