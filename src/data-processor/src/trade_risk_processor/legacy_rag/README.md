# legacy_rag (archived)

The milestone-2 data processor, kept for reference. It is not maintained and nothing runs it: the pipeline, the
Dockerfile and `uv run pytest` (which collects `tests/` only) all ignore this folder. The processor now runs layer 1
(`trade_risk_processor/steps.py`, [src/data-processor/README.md](../../../README.md)).

What it did, in three steps (`processor process | index | query START END`):

- **Filter.** It kept an article when its `V2Themes` held one of nine trade themes (`config.TRADE_THEMES`, the same set
  as the `cqiao` baseline in `layer1_eval`). On the layer-1 tune weeks that rule's recall is 64.0% and 61.5%, at a
  pass share of 11.4% ([LEADERBOARD.md](../../../experiments/layer1/LEADERBOARD.md)).
- **Deduplicate.** It deduplicated by URL, then by lower-cased title, within the run window only.
- **Chunk, embed, index.** One short document per article (title, source, countries, organizations, trade themes),
  chunked, embedded with `sentence-transformers/all-MiniLM-L6-v2` through fastembed, and indexed into a Chroma
  collection per window.

Running it again needs `chromadb-client` and `fastembed`, which are no longer dependencies of the service. The last
commit where it ran in `docker-compose.yml` (data-processor -> vector-indexer -> rag-query) is `ce67f87`; check that
commit out to run it as it was. Its tests are in `tests/`, with imports pointing here.
