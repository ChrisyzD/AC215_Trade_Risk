"""Layer-2 evaluation: score a Jev question set on layer 1's pass set, against the frozen relevance labels.

Layer 2 decides which of the articles layer 1 passes go on to the LLM layer, so it is judged on the relevant articles
it drops (recall) and on how many articles it keeps (retention). Not part of the pipeline. See
experiments/layer2/README.md.
"""
