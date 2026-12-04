#!/bin/bash
# Primary configuration first, then the two pre-specified comparisons. Sequential (CPU). Offline W&B until credentials exist.
cd "$(dirname "$0")/../.." || exit 1
unset VITE_API_URL
export CODE_VERSION="$(git rev-parse --short HEAD)-wip" \
  WANDB_MODE=${WANDB_MODE:-offline} WANDB_DIR=${CLUSTERING_MODEL_WORK:-/work}/wandb
mkdir -p "$WANDB_DIR"
P=experiments/pairwise_finetune/train_pairwise.py
python $P --name primary_direct_constrained_event --supervision direct_only --balance constrained_event
python $P --name cmp_direct_plus_closure_constrained_event --supervision direct_plus_closure --balance constrained_event
python $P --name cmp_direct_component --supervision direct_only --balance component
