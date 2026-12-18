# Milestone 5: Kubernetes deployment and scaling

The API and the web app run on the GKE Autopilot cluster `trade-risk` (us-east4) at **http://8.234.166.203/**.
How it is built, deployed and rolled back: [`src/deployment/k8s/README.md`](../../src/deployment/k8s/README.md).
Continuous deployment: every merge to `main` (formerly `milestone5`) that passes CI runs `.github/workflows/deploy.yml`,
which builds both images tagged with the commit, applies the manifests, waits for the rollouts and smoke-tests the
public URL.

## Autoscaling

Each app has a HorizontalPodAutoscaler ([`base/autoscaling.yaml`](../../src/deployment/k8s/base/autoscaling.yaml)).
Autopilot adds a node when new pods do not fit and removes it once idle.

| | API | Web app |
|---|---|---|
| Pods | 2 to 4 | 2 to 4 |
| Measure | CPU of the `api` container against 70% of its 250m request (175m) | CPU of the `web` container against 70% of its 100m request (70m) |
| Adds pods | after 10 minutes above the target | at once (Kubernetes' default) |
| Removes pods | after 15 minutes below it | after 5 minutes (Kubernetes' default) |

**Built 2026-12-18 (branch `feat/k8s-autoscaling`); not yet observed scaling on the cluster.** The autoscalers reach
the cluster with the deploy of this change. The log of a run (below) goes here once it has run.

### Why these settings

The data: the CPU of every API and web container, minute by minute, from 2026-12-10 20:39 to 2026-12-18 20:33 UTC
(Cloud Monitoring, `kubernetes.io/container/cpu/core_usage_time`), the API's request log, and the deploy logs.

- **The container, not the pod.** GKE adds a Cloud Storage FUSE sidecar to each API pod with its own 250m request,
  and it idles (1 to 2m). Over the whole pod, the API's load would read as half.
- **Ten minutes before adding API pods.** At rest an API pod uses 2 to 4m. With one page of the site open, each new
  batch (every 15 minutes) cost the pods that answered the page's next requests (`POST /v2/stories`,
  `POST /v2/official`) 300m to 1,100m for 2 to 9 minutes, mostly after answering. Each pod reads and groups a new batch
  for itself once a request asks for it (`v2/live.py`, `Feed`), so more pods do not share that work. One visitor
  thus passes the target for minutes at a time. Replaying the 8 days (the pods' average above 175m for the whole
  wait; each pod's first 5 minutes left out, as the autoscaler sets a new pod's CPU aside):

  | Wait before adding pods | Times pods would have been added in 8 days |
  |---|---|
  | none (1 minute) | 233 |
  | 3 minutes | 193 |
  | 5 minutes | 31 |
  | 8 minutes | 5 |
  | **10 minutes** | **1** |
  | 12 minutes | 0 |

  The autoscaler looks every 15 seconds at samples shorter than a minute, so it may see a few short peaks this
  replay averages away; a 10-minute wait absorbs those too.
- **Fifteen minutes before removing API pods.** A new API pod took 1.4 to 2.2 minutes to be ready in the deploys of
  2026-12-13 and 14, and 4 minutes on 2026-12-15 (the deploy that failed on the 6-minute rollout wait). Once ready, it
  answers a trade it has not read in 17 to 38 seconds, since each pod keeps its relevance answers in memory. A pod
  removed soon after it was added has cost that and served little.
- **At most 4 pods.** Each API pod has its own model budget (`API_DAY_BUDGET_USD`, $1.50 a day, kept in its memory),
  so 4 pods may spend $6 a day instead of $3, and a pod added during the day starts at $0.
- **The web app** never passed 4m of its 100m in the 8 days. Its autoscaler is there for a flood of visitors and
  keeps Kubernetes' default timing.

### What changed with it

- The Deployments no longer set `replicas`, which each deploy would otherwise reset.
- `k8s.sh deploy` first drops `spec.replicas` from kubectl's record of the last apply (`forget_replicas`, done once).
  Without it, the first `kubectl apply` would set both apps to 1 pod, Kubernetes' default for a field that is
  removed. This is the method the Kubernetes documentation gives for moving a Deployment to an autoscaler.
- The rollout wait is 15 minutes (`ROLLOUT_TIMEOUT`, 6 before), and the deploy job's limit is 45 minutes (30 before).
  At 3 or 4 replicas the API's rollout replaces 2 pods at a time (`maxSurge: 50%`); at 2 it replaces 1, as before.
- `k8s.sh scale <app> <n>` pins an app at n pods by setting its autoscaler's floor and ceiling to n, and
  `k8s.sh scale <app> auto` restores the range of the last deploy. `k8s.sh status` lists the autoscalers, and
  `k8s.sh load` (below) is new.

### Checked before the deploy (2026-12-18)

Server-side dry runs on the cluster (Kubernetes 1.36.6, Autopilot; nothing saved):

- Both autoscalers are accepted as written.
- Applying the new manifests without `forget_replicas` would set both Deployments to 1 replica.
- `forget_replicas`' two commands (`kubectl apply view-last-applied`, `kubectl apply set-last-applied`) are accepted
  on both Deployments.

Not checked: the autoscalers' behaviour under load, and the first deploy itself.

### How to see it work

```bash
src/deployment/k8s/k8s.sh load 15 2   # 15 minutes of requests from a pod in the cluster, 2 loops
src/deployment/k8s/k8s.sh status      # from another terminal, every few minutes: the autoscalers' TARGETS, REPLICAS
```

The load asks for the duty cases' first page through the web app (`/api/v2/measures?limit=50`: no model call, about
50 ms of the API's CPU per request). What should happen: the API's CPU passes 175m at once; a third and fourth pod
start about 10 minutes in and serve 1.5 to 4 minutes later; about 15 minutes after the load ends, the API is back
to 2 pods. The site is slower while the load runs.

## Manual scaling

When this log was taken, `k8s.sh scale` ran `kubectl scale deployment/<app> --replicas=<n>` in the `trade-risk`
namespace, waited for the rollout, then listed the pods. Since the autoscalers, it sets the autoscaler's floor and
ceiling to n, and `auto` gives back the range of the last deploy:

```bash
src/deployment/k8s/k8s.sh scale api-service 5      # up
src/deployment/k8s/k8s.sh scale api-service auto   # back to the autoscaler (2 to 4)
```

Log of the first run, the API going from 2 to 5 replicas and back to 2 (2026-12-10, commit e9cb968, before the
autoscalers). The three new pods were serving 11 seconds after the command; scaling down terminated exactly those
three:

```
2026-12-10T07:39:50Z
$ k8s.sh scale api-service 5
deployment.apps/api-service scaled
Waiting for deployment "api-service" rollout to finish: 2 out of 5 new replicas have been updated...
Waiting for deployment "api-service" rollout to finish: 2 of 5 updated replicas are available...
Waiting for deployment "api-service" rollout to finish: 3 of 5 updated replicas are available...
Waiting for deployment "api-service" rollout to finish: 4 of 5 updated replicas are available...
deployment "api-service" successfully rolled out
NAME                           READY   STATUS    RESTARTS   AGE     IP           NODE                                        NOMINATED NODE   READINESS GATES
api-service-6dcbcdd486-6kvz9   1/1     Running   0          3m43s   10.35.0.6    gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
api-service-6dcbcdd486-9rpmg   1/1     Running   0          11s     10.35.0.20   gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
api-service-6dcbcdd486-mq4xw   1/1     Running   0          11s     10.35.0.22   gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
api-service-6dcbcdd486-s7wbd   1/1     Running   0          3m43s   10.35.0.7    gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
api-service-6dcbcdd486-thxf6   1/1     Running   0          11s     10.35.0.21   gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>

2026-12-10T07:40:03Z
$ k8s.sh scale api-service 2
deployment.apps/api-service scaled
deployment "api-service" successfully rolled out
NAME                           READY   STATUS        RESTARTS   AGE     IP           NODE                                        NOMINATED NODE   READINESS GATES
api-service-6dcbcdd486-6kvz9   1/1     Running       0          3m45s   10.35.0.6    gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
api-service-6dcbcdd486-9rpmg   1/1     Terminating   0          13s     10.35.0.20   gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
api-service-6dcbcdd486-mq4xw   1/1     Terminating   0          13s     10.35.0.22   gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
api-service-6dcbcdd486-s7wbd   1/1     Running       0          3m45s   10.35.0.7    gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
api-service-6dcbcdd486-thxf6   1/1     Terminating   0          13s     10.35.0.21   gk3-trade-risk-nap-fcbz4hiy-36ecb0ab-jh9w   <none>           <none>
```
