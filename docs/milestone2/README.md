# Milestone 2 evidence

Outputs of a real run of the pipeline (`make clean && make run`, from an empty `data/` and empty volumes) on snapshot `gkg-20260901000000-20260901014500` (2026-09-01 00:00 to 01:45 UTC, 8 GKG batches).

| File | What it shows |
|---|---|
| [pipeline-run.log](pipeline-run.log) | Full `make run` log: image builds, then collector (8 batches, 8,676 articles) → processor (562 trade docs, 562 chunks) → indexer (562 chunks into Chroma) → rag-query, every step exiting 0 |
| [sample-input-output.json](sample-input-output.json) | Small input → output sample: 3 clean GKG rows and the chunk text each one becomes |
| [retrieval-example.json](retrieval-example.json) | One end-to-end retrieval: the query, then the top 5 chunks with cosine distance, URL, source, countries, themes |
| [manifest.json](manifest.json) | Data version record of the processing step: the 8 input files with SHA-256, settings, output hashes, code version |
| [index.json](index.json) | Data version record of the indexing step: collection, embedding model, chunk count, manifest hash |
| [memory.txt](memory.txt) | Peak memory per container |

Reproduce: `make run`, then `docker compose run --rm --no-deps -T rag-query > retrieval-example.json`.

## Screenshots

The pipeline running on the Compute Engine VM (`src/deployment/vm/vm.sh create`, `deploy`, `run`).

Compute Engine VM instances page: `trade-risk-vm` (us-east4-a) running.

![trade-risk-vm running in Compute Engine](screenshots/gcp-vm-instances.png)

`src/deployment/vm/vm.sh status`: the VM is `RUNNING` (`e2-standard-2`), ChromaDB is healthy, and data-collector, data-processor, vector-indexer and rag-query all exited 0 on commit `d0f59be`.

![vm.sh status showing every pipeline step exited 0 on the VM](screenshots/vm-pipeline-status.png)
