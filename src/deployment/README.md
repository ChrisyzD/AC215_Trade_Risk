# Deployment

Infrastructure for GCP: the API and the web app on Kubernetes (`k8s/`, deployed on every merge to `milestone5`; see [`k8s/README.md`](k8s/README.md)), and one Compute Engine VM that runs the whole `docker compose` pipeline (`vm/`). The collector's Cloud Run Job and Cloud Scheduler setup live in [`src/data-collector/deploy/gcp.sh`](../data-collector/deploy/gcp.sh), and the API's Cloud Run service in [`src/api-service/deploy/gcp.sh`](../api-service/deploy/gcp.sh).

## Pipeline VM (`vm/vm.sh`)

`trade-risk-vm` in `us-east4-a` (project `dulcet-record-511903-t2`): Debian 12, `e2-standard-2` (2 vCPU, 8 GB), 30 GB disk. `vm/startup.sh` installs Docker Engine and the Compose plugin on first boot. The VM builds the images itself (amd64), so nothing is pushed to a registry.

```bash
src/deployment/vm/vm.sh create   # one time: enables Compute Engine, creates the service account and the VM
src/deployment/vm/vm.sh deploy   # copy the committed tree (git archive HEAD) to ~/trade-risk, wait for Docker
src/deployment/vm/vm.sh run      # make run on the VM; log in ~/trade-risk/logs/
src/deployment/vm/vm.sh status   # VM state, external IP, containers and their exit codes
src/deployment/vm/vm.sh ssh      # shell; then: cd trade-risk && sudo make status
src/deployment/vm/vm.sh stop     # stop paying for compute when you are done (the disk is kept)
src/deployment/vm/vm.sh start    # start it again
src/deployment/vm/vm.sh delete   # remove the VM and its disk
MACHINE=<type> src/deployment/vm/vm.sh create   # another machine type at creation (default e2-standard-2)
```

### The live app on the VM

```bash
src/deployment/vm/vm.sh grant    # one time: the VM's service account may read gs://trade-risk-data and call Vertex AI
src/deployment/vm/vm.sh open     # one time: firewall rule trade-risk-web, tcp:80 and tcp:443 to this VM's tag only
src/deployment/vm/vm.sh deploy   # the committed tree
src/deployment/vm/vm.sh live     # API, web app behind Caddy (HTTPS) and the live path: https://<a-b-c-d>.sslip.io/
src/deployment/vm/vm.sh logs     # the live path's last lines (docker logs of trade-risk-processor-live)
LINES_N=200 src/deployment/vm/vm.sh logs   # more lines (default 30)
```

```bash
src/deployment/vm/vm.sh publish  # every 2 minutes: live/, official/, forecasts/, links/lines/ and grouping/ to the serving bucket
src/deployment/vm/vm.sh publish off   # remove that timer (the bucket keeps its last copy)
src/deployment/vm/vm.sh events   # the event pipeline: images, events-tick and its settings (see below)
src/deployment/vm/vm.sh events on   # its timer; `events off` stops it
```

The event pipeline (`src/event-pipeline`) groups the live news into events in `data/grouping`; `publish` copies it to
`gs://dulcet-record-511903-t2-serving/grouping` (the revisions, then the `CURRENT.json` pointer), which the API pods
read (`API_EVENT_MEMBERSHIP_PATH`). Until a grouping is published the API serves storyline cards. Its settings are
`/etc/default/events-tick` on the VM, from `vm/events-tick.defaults`: no paid extraction until `EVENTS_LIVE=1` there, then
at most `EVENTS_MAX_COST_USD` (1) an extraction run (one scope of one day) and `EVENTS_DAY_CAP_USD` (6) a UTC day. The BGE model cache goes to
`~/trade-risk/data/models/hf_cache` once. Details: [`src/event-pipeline/README.md`](../event-pipeline/README.md#vm-setup).

The live path copies the week's batches from the collector's bucket and reads a week from its Monday (UTC): start it
on a Monday, or expect it to process the earlier days of the week first (about $7 a day, within `LIVE_DAY_BUDGET_USD`).
The page is open to anyone, so three limits hold the bill: `LIVE_DAY_BUDGET_USD` (12) and `LIVE_TOTAL_BUDGET_USD` (150)
for reading the news, `API_DAY_BUDGET_USD` (3) for what visitors' requests call; past the last one the rule-based
reader and the matched shortlist answer until the next UTC day. Only ports 80 and 443 are open, to Caddy (`web-tls`,
compose profile `tls`), which gets a Let's Encrypt certificate and redirects HTTP to HTTPS; the API is reached through
the web app's `/api`. The site name is `<a-b-c-d>.sslip.io`, derived from the external IP, unless `SITE_HOST` is set.
The external IP is ephemeral: it changes when the VM is stopped and started, and the name with it. No domain.

Prefix any command with `DRY_RUN=1` to print the commands that change GCP instead of running them. `deploy` refuses to run with uncommitted changes, so the code on the VM always matches a commit; that commit is passed to `make run` as `GIT_SHA` (stored in `~/trade-risk/.git-sha`).

**Credentials**: the VM runs as `trade-risk-vm@<project>.iam.gserviceaccount.com`. Until `grant` (and `k8s.sh serving`, which lets it write the serving bucket) it has **no IAM roles**: the pipeline only downloads public GDELT files and writes to the VM's disk. If a container later needs GCP (e.g. `COLLECTOR_GCS_BUCKET`), grant that service account the narrowest role on the one resource (e.g. `roles/storage.objectViewer` on `gs://trade-risk-data`); client libraries get its token from the metadata server (Application Default Credentials). No key file is ever created or copied to the VM.

**Network**: the VM gets an external IP for outbound downloads. Beyond the default network's rules only `vm.sh open` opens ports (tcp:80 and tcp:443, for Caddy), so Chroma (8001) and Postgres (5432) are not reachable from the internet. To use one from your laptop, forward it over SSH: `gcloud compute ssh trade-risk-vm --zone=us-east4-a -- -L 8001:localhost:8001`.

**Cost**: an `e2-standard-2` costs roughly $0.07 per hour while running; a stopped VM only costs its 30 GB disk (about $3 per month). Stop it after each session.
