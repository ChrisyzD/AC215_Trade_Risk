"""The offline event dataset: articles with weak (AI) event labels, rebuilt from the committed gold files.

Three tables are kept apart so that no source field is ever filled from a label or a model:
  articles     source data as the gold files hold it; text and GKG metadata stay null until they are collected
  weak_labels  the AI event labels and where they come from; never independent ground truth
  splits       derived: dedupe keys, near-duplicate groups, split units and partitions, pilot membership
Model outputs (LLM event extraction, encoder embeddings, clusters) get their own table later; schema.PREDICTIONS
fixes its columns.
"""
