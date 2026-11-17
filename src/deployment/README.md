# Deployment

Infrastructure for GCP. So far: one Compute Engine VM that runs the whole `docker compose` pipeline (`vm/`). The collector's Cloud Run Job and Cloud Scheduler setup live in [`src/data-collector/deploy/gcp.sh`](../data-collector/deploy/gcp.sh), and the API's Cloud Run service in [`src/api-service/deploy/gcp.sh`](../api-service/deploy/gcp.sh).

## Pipeline VM (`vm/vm.sh`)

`trade-risk-vm` in `us-east4-a` (project `dulcet-record-511903-t2`): Debian 12, `e2-standard-2` (2 vCPU, 8 GB), 30 GB disk. `vm/startup.sh` installs Docker Engine and the Compose plugin on first boot. The VM builds the images itself (amd64), so nothing is pushed to a registry.

```bash
src/deployment/vm/vm.sh create   # one time: enables Compute Engine, creates the service account and the VM
src/deployment/vm/vm.sh deploy   # copy the committed tree (git archive HEAD) to ~/trade-risk, wait for Docker
src/deployment/vm/vm.sh run      # make run on the VM; log in ~/trade-risk/logs/
src/deployment/vm/vm.sh status   # VM state, external IP, containers and their exit codes
src/deployment/vm/vm.sh ssh      # shell; then: cd trade-risk && sudo make status
src/deployment/vm/vm.sh stop     # stop paying for compute when you are done (the disk is kept)
src/deployment/vm/vm.sh delete   # remove the VM and its disk
```

Prefix any command with `DRY_RUN=1` to print the commands that change GCP instead of running them. `deploy` refuses to run with uncommitted changes, so the code on the VM always matches a commit; that commit is passed to `make run` as `GIT_SHA` (stored in `~/trade-risk/.git-sha`).

**Credentials**: the VM runs as `trade-risk-vm@<project>.iam.gserviceaccount.com`, which has **no IAM roles**: the pipeline only downloads public GDELT files and writes to the VM's disk. If a container later needs GCP (e.g. `COLLECTOR_GCS_BUCKET`), grant that service account the narrowest role on the one resource (e.g. `roles/storage.objectViewer` on `gs://trade-risk-data`); client libraries get its token from the metadata server (Application Default Credentials). No key file is ever created or copied to the VM.

**Network**: the VM gets an external IP for outbound downloads. No ports are opened beyond the default network's rules, so Chroma (8001) and Postgres (5432) are not reachable from the internet. To use one from your laptop, forward it over SSH: `gcloud compute ssh trade-risk-vm --zone=us-east4-a -- -L 8001:localhost:8001`.

**Cost**: an `e2-standard-2` costs roughly $0.07 per hour while running; a stopped VM only costs its 30 GB disk (about $3 per month). Stop it after each session.
