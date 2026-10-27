# Data Processor

Turns the collector's clean GKG Parquet into a searchable ChromaDB collection: filters to trade news, builds one text document per article, chunks it, embeds the chunks, and indexes them. One image, three steps (`processor process | index | query`), each run as its own container in `docker-compose.yml`.

## Run

```bash
uv sync
export PROCESSOR_DATA_DIR=../../data CHROMA_PORT=8001        # repo data/ and the compose Chroma on the host
uv run processor process 20260901000000 20260901014500      # clean Parquet -> docs + chunks
uv run processor index   20260901000000 20260901014500      # chunks -> Chroma (needs `docker compose up -d chromadb`)
uv run processor query   20260901000000 20260901014500 "tariffs on steel" -k 5
uv run pytest
```

The two timestamps are the window (UTC, inclusive). They name the snapshot `gkg-<start>-<end>`, so all three steps agree on which data they use. In compose, the window comes from `PIPELINE_START` / `PIPELINE_END`.

## Jev question lab

`jev-lab` compares sets of Jev questions for the layer-2 news filter on the gold weeks, with a shared leaderboard. It is not part of the three pipeline steps and needs `uv sync --group jev` plus `TYPESAFE_API_KEY`. See [experiments/README.md](experiments/README.md).

## Layer-1 evaluation

`layer1-eval` scores a layer-1 (pre-Jev) filter against frozen weekly frames and blind relevance labels on a stratified sample: exact pass counts and recall against every relevant article, with the selection rules for replacing the current filter. Also outside the pipeline. See [experiments/layer1/README.md](experiments/layer1/README.md).

## Steps

| Step | Reads | Writes |
|---|---|---|
| `process` | `clean/gkg/{ts}.parquet` for every batch in the window | `processed/<snapshot>/docs.parquet`, `chunks.parquet`, `manifest.json` |
| `index` | `processed/<snapshot>/chunks.parquet` | Chroma collection `<snapshot>-all-minilm-l6-v2` (rebuilt each run), `processed/<snapshot>/index.json` |
| `query` | that collection | top-k chunks as JSON on stdout |

- **Filter**: an article is kept if its `V2Themes` contain one of `TRADE_THEMES` in `config.py` (e.g. `WB_698_TRADE`, `ECON_TRADE_DISPUTE`, `SANCTIONS`) and it has a title. Duplicates are dropped by URL, then by normalized title (syndicated stories run on many sites: about 40% of trade docs in the sample window).
- **Document**: title + source and publish time + countries (one per country code) + organizations + trade themes. GKG has no article body, so documents are short and nearly all fit in one chunk.
- **Chunking**: `chunk_text` splits by words, 200 per chunk with 40 overlap (`CHUNK_WORDS`, `CHUNK_OVERLAP`). Chunk ids are `<GKGRECORDID>-<n>`, stable across reruns.
- **Embedding**: `sentence-transformers/all-MiniLM-L6-v2` (384 dims) through `fastembed` (ONNX runtime, no PyTorch), so indexing peaks around 650 MB. The model is downloaded at image build time into `/models`, so it is pinned with the image and runs need no download. Collections use cosine distance.

## Data version record

`manifest.json` lists every input file with its SHA-256 and row count, the filter and chunk settings, the outputs with their hashes, and `code_version` (the git commit the image was built from, passed as build arg `GIT_SHA` by `make run`; `dev` when built without make). `index.json` records the collection name, embedding model, chunk count, and the SHA-256 of the manifest it indexed. Together they say exactly which data, code, and model produced a collection.

## Code

| File | Role |
|---|---|
| `config.py` | Constants and env-driven settings |
| `process.py` | GKG fields -> docs -> chunks (pure, no I/O) |
| `embed.py` | Embedding model wrapper and collection naming |
| `steps.py` | The three steps with their I/O and manifests |
| `cli.py` | CLI |
