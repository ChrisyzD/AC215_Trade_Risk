## Clustering quality (B3, common eligible mentions of both references)

| Method | Run | Evaluated | Clusters (all / on evaluated) | Singletons (all / on evaluated) | Opus P | Opus R | Opus F1 | Grok P | Grok R | Grok F1 |
|---|---|---|---|---|---|---|---|---|---|---|
| bge | m2_bge | 367 | 331 / 243 | 228 / 179 | 0.866 | 0.978 | 0.919 | 0.876 | 0.973 | 0.922 |
| llm_batch | m1_llm_batch | 367 | 413 / 278 | 321 / 231 | 0.987 | 0.982 | 0.985 | 0.991 | 0.968 | 0.980 |
| bge_pairs | m3c_hybrid_reject_lo_0.75 | 367 | 409 / 272 | 307 / 219 | 0.966 | 0.977 | 0.972 | 0.973 | 0.966 | 0.969 |
| bge_pairs | m3b_hybrid_reject_lo_0.70 | 367 | 401 / 267 | 290 / 209 | 0.962 | 0.984 | 0.973 | 0.971 | 0.974 | 0.973 |
| bge_pairs | m3a_hybrid_reject_lo_0.65 | 367 | 396 / 264 | 285 / 208 | 0.955 | 0.993 | 0.974 | 0.964 | 0.985 | 0.974 |
| bge_cluster_hybrid | v2b_cluster_hybrid_reject_lo_0.70 | 367 | 408 / 277 | 312 / 227 | 0.990 | 0.983 | 0.986 | 0.994 | 0.969 | 0.981 |

Opus vs Grok on the same 367 mentions: B3 P 1.000 / R 0.982 / F1 0.991.

## Computational efficiency

| Run | Total s | Embedding s (cold; cache hit) | LLM s (sum of requests) | Workers | Logical batches | API requests | Repairs | Retries | Invalid answers | Cache hits | Input tokens | Output tokens | Incremental cost | Equivalent uncached | Unresolved | Reconciliation complete |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| m2_bge | 2.7 | 2.7; cold | 0.0 | - | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | $0.0000 | $0.0000 | {} | n/a |
| m1_llm_batch | 45.3 | n/a | 45.2 | 4 | 18 | 1 | 0 | 0 | 0 | 17 | 56173 | 11149 | $0.1679 | $0.5995 | {"mentions": 0, "clusters": 0} | True |
| m3c_hybrid_reject_lo_0.75 | 448.8 | 2.7; cache hit | 1487.5 | 4 | 40 | 47 | 7 | 16 | 7 | 0 | 317517 | 32781 | $0.7221 | $0.7221 | {"pairs": 0} | n/a |
| m3b_hybrid_reject_lo_0.70 | 504.7 | 2.7; cache hit | 1788.7 | 4 | 70 | 89 | 19 | 14 | 19 | 0 | 576779 | 66720 | $1.3656 | $1.3656 | {"pairs": 0} | n/a |
| m3a_hybrid_reject_lo_0.65 | 788.3 | 2.7; cache hit | 2654.8 | 4 | 124 | 152 | 28 | 45 | 29 | 0 | 947629 | 112755 | $2.2671 | $2.2671 | {"pairs": 20} | n/a |
| v2b_cluster_hybrid_reject_lo_0.70 | 171.4 | 2.7; cache hit | 171.2 | 1 | 14 | 13 | 0 | 0 | 0 | 1 | 145545 | 29480 | $0.4394 | $0.4654 | {"mentions": 0, "clusters": 0} | True |

## Pair-based Hybrid (V1, archived) diagnostics

| Run | Candidate pairs | HIGH / UNCERTAIN / LOW | SAME / RELATED / DIFFERENT / UNCERTAIN | Cannot-links | Unresolved pairs | Merges (LLM SAME / HIGH) | Merges refused by cannot-link |
|---|---|---|---|---|---|---|---|
| m3c_hybrid_reject_lo_0.75 | 4885 | 499 / 798 / 3588 | 315 / 349 / 134 / 0 | 483 | 0 | 177 / 77 | 222 |
| m3b_hybrid_reject_lo_0.70 | 4885 | 499 / 1386 / 3000 | 367 / 652 / 366 / 1 | 1018 | 0 | 189 / 73 | 291 |
| m3a_hybrid_reject_lo_0.65 | 4885 | 499 / 2468 / 1918 | 372 / 928 / 1147 / 1 | 2075 | 20 | 194 / 73 | 263 |

## Cluster-level Hybrid (V2) routing

| Run | Mentions routed to the LLM | Initial BGE clusters | Affected / unaffected | Uncertain pairs (inside one cluster) | Local clusters | Merged by reconciliation |
|---|---|---|---|---|---|---|
| v2b_cluster_hybrid_reject_lo_0.70 | 518 (78.1%) | 331 | 196 / 135 | 1386 (759) | 410 | 137 |
