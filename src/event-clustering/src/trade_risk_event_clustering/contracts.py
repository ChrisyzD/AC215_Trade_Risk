"""Shared inference names and table interfaces. Offline reference contracts live in the model package."""

# Benchmark methods: llm_batch (M1), bge (M2), the Hybrid, finetuned_bge (M4), the fine-tuned Hybrid.
# Active Hybrid = V2 cluster-level: bge_cluster_hybrid / finetuned_bge_cluster_hybrid.
# Archived Hybrid V1 (pair-level, experimental): bge_pairs / finetuned_bge_pairs.
# llm, bge_hybrid and finetuned_bge_hybrid are the earlier sequential implementations, kept as historical baselines.
METHODS = ("llm", "bge", "bge_hybrid", "finetuned_bge", "finetuned_bge_hybrid", "llm_batch", "bge_pairs", "finetuned_bge_pairs",
           "bge_cluster_hybrid", "finetuned_bge_cluster_hybrid")
