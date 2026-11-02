"""Layer-1 evaluation: score a cheap pre-Jev news filter against frozen weekly frames and frozen Jev answers.

Layer 1 exists to save Jev calls, so its only loss is an article Jev would have kept that layer 1 dropped. Not part of
the pipeline, which imports only the selected rule (mine_vocab) from here. See experiments/layer1/README.md.
"""
