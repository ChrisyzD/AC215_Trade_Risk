# Milestone 5: Kubernetes deployment and scaling

The API and the web app run on the GKE Autopilot cluster `trade-risk` (us-east4) at **http://8.234.166.203/**.
How it is built, deployed and rolled back: [`src/deployment/k8s/README.md`](../../src/deployment/k8s/README.md).
Continuous deployment: every merge to `milestone5` that passes CI runs `.github/workflows/deploy.yml`, which builds both
images tagged with the commit, applies the manifests, waits for the rollouts and smoke-tests the public URL.

## Manual scaling

Commands (`k8s.sh scale` runs `kubectl scale deployment/<app> --replicas=<n>` in the `trade-risk` namespace, waits
for the rollout, then lists the pods):

```bash
src/deployment/k8s/k8s.sh scale api-service 5   # up
src/deployment/k8s/k8s.sh scale api-service 2   # down
```

Log of the first run, the API going from 2 to 5 replicas and back to 2 (2026-12-10, commit e9cb968). The three new
pods were serving 11 seconds after the command; scaling down terminated exactly those three:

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
