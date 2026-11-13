# The Jev student

A small model trained to imitate layer 2 (Jev, question set `v2_mean`) from the same article fields, using only Jev
answers that are already cached: no new Jev calls. It exists for AC215 milestone 3 (experiment tracking, training on
Vertex AI, a Vertex AI pipeline, a deployed model API with monitoring). **For now it is a learning exercise:
production layer 2 is Jev, and the student's results are not used to change it.**

Code: the snapshot builder is `layer2_eval/student.py` (`layer2-eval student-snapshot`); training, evaluation and the
Vertex jobs are in `src/model-training`; the pipeline in `src/ml-workflow`; the API in `src/model-deploy`.

## Data: snapshot `sdbfc578052`

Built by `uv run layer2-eval student-snapshot` from frozen files only (every input and output is in
`experiments/layer1/manifest.json`). Copy in `gs://trade-risk-ml/snapshots/sdbfc578052/`.

The pipeline (src/ml-workflow) builds it again in the cloud from the same inputs, copied to
`gs://trade-risk-ml/frozen/layer1/` by `layer2-eval student-inputs --upload` (about 4.8 GB: the three weeks' frames,
their Jev caches, the pass sets, 20261005's labels and retention sample, the frozen v2_mean scores). Each frozen input
is checked against the manifest's sha256, and the snapshot must come out byte for byte as the copy in the bucket:
rebuilt here into another folder it does (same id, same sha256 for all four tables). The test week is not uploaded.

| Week | Split | Pass set | Jev v2_mean answers | Labels |
|---|---|---|---|---|
| 20260921 | train | 58,783 | all 58,783 | not used |
| 20260928 | train | 56,881 | all 56,881 | not used |
| 20261005 | val | 60,031 | 11,995 (labelled pass rows + retention sample) | 5,289 (1,658 pass layer 1) |
| 20261019 | test | 58,955 | only in the test snapshot, built after the final choice | |

- **Fields.** The student sees what Jev saw minus the date: title, source, URL words, locations, organizations
  (`jev_lab.inputs.state`, so the text is Jev's input row for row; a test checks it). The training weeks are in
  September and October and the student scores later articles, so a date could only teach it something false.
- **Teacher.** `p_policy`, `p_disruption`, `p_none` (Jev's category probabilities, they sum to 0.99-1.00),
  `trade_effect`, and `score = (1 - p_none + trade_effect) / 2`. The builder checks the scores against
  layer2_eval's frozen v2_mean files. At 0.605 the training weeks keep 13.2% and 11.9%, as in production.
- **20261012** has no frozen pass set, retention sample or Jev answers, so it is not used.

## Evaluation and decision rules (written before any student result)

All metrics come from `layer2_eval`: `Evaluator` with a hand-built `SetScores` (the same code path as every question
set, checked to give v2_mean's own numbers back). The student scores every pass row; retention is read on the
retention sample, the scope v2_mean has on 20261005, so the two are paired.

1. **Selection, on 20261005 only.** Primary: recall under the 12% retention budget (the production budget), with its
   95% interval and the paired difference to v2_mean. Secondary: agreement with Jev on the retention sample (keep
   decisions at the 12% budget, Spearman of the score, mean absolute score difference). The final candidate is the
   student with the highest recall at 12%; within 0.5 pt, the one that agrees with Jev more. It is written to
   `final_candidate.json`.
2. **Registration gate (pipeline).** A trained student is registered only if its recall at 12% on 20261005 is at
   least 0.90 and not below that of the student registered now (if any). Since 2026-11-12 the registered student is
   the version of `jev-student` marked `champion` in the Vertex AI Model Registry; the rule itself is unchanged.
3. **Test week, once.** The final candidate alone is scored on 20261019, once, and the run is logged in
   `final_runs.jsonl`; a second run is refused. layer2_eval's own guards on that week live in its CLI only, so the
   student keeps its own log. The result is reported next to v2_mean's numbers on that week. For now it is a learning
   report and is not used to change layer 2. (2026-11-13: this sentence said the result cannot be used to change
   layer 2; the procedure is unchanged.)

## Results

### Validation week, 20261005: the choice

Official numbers (layer2_eval, 1,000 bootstrap draws, retention read on the sample), recall under the 12% budget.
v2_mean's recall on the same rows is 0.9685. Agreement with Jev is on the retention sample.

| Run | Trained | Recall at 12% [95% CI] | Minus v2_mean [95% CI] | Keep agreement | Spearman | MAE |
|---|---|---|---|---|---|---|
| `minilm-20261113t141720z-4cfd88` | the pipeline, Spot T4 | 0.9362 [0.897, 0.973] | −0.0323 [−0.075, +0.003] | 0.9453 | 0.9307 | 0.0605 |
| `minilm-20261112T175100Z-4919e8` | a Vertex AI job, Spot T4 | the same in every number | | | | |
| `minilm-20261112T161204Z-845dd2` | this machine, RTX 5070 Ti | 0.9333 [0.891, 0.967] | −0.0352 [−0.082, −0.002] | 0.9465 | 0.9307 | 0.0612 |
| `tfidf-20261113t135708z-d6350d` | the pipeline, CPU | 0.8704 [0.807, 0.922] | −0.0981 [−0.167, −0.046] | 0.9278 | 0.8785 | 0.0848 |
| `tfidf-20261112T171103Z-baa555` | a Vertex AI job, CPU | the same in every number | | | | |
| `tfidf-20261112T160744Z-2add55` | this machine | 0.8690 [0.804, 0.921] | −0.0996 [−0.167, −0.045] | | | |

At 15% and 20% the MiniLM student keeps 0.9570 and 0.9763 of the relevant articles (v2_mean 0.9850 and 0.9864), and
it needs 13.0% of the pass set to reach recall 0.95, where v2_mean needs 8.9%.

**Final candidate: `minilm-20261113t141720z-4cfd88`** ([final_candidate.json](final_candidate.json)). The two
MiniLM runs on a T4 are the same model; 4cfd88 is the registered one. 845dd2 is within 0.5 pt, so rule 1 turns to
agreement, and its three measures split: keep agreement favours 845dd2, the score MAE favours 4cfd88, Spearman is
equal. Read as no difference, the primary measure decides, and 4cfd88 has the higher recall. The rule had not said how
to combine the three measures; this reading was fixed after the validation numbers and before the test week.

The pipeline's gate (rule 2) registered 4cfd88 as version 1 of `jev-student`, the `champion`, and stopped the TF-IDF
run (0.8704 < 0.90).

**The served model gives the same numbers.** The test week is scored the way the API serves (ONNX Runtime with the
bundle's tokenizer, `student predict`). On 20261005 that path gives the numbers above to the fourth decimal
([minilm-20261113t141720z-4cfd88.onnx.w20261005.json](results/minilm-20261113t141720z-4cfd88.onnx.w20261005.json)):
its scores differ from training's (torch in fp16 on the T4) by 0.0008 at most and 0.00006 on average, and 2 of the
60,031 keep decisions differ.

### Test week, 20261019: once, on 2026-11-13

The test snapshot `tb03e85e46b` (the pass set, Jev's answers on the labelled and sampled rows, the labels and the
retention sample of 20261019) was built after the final choice and stays local. The final candidate scored all 58,955
pass rows; the run is in [final_runs.jsonl](final_runs.jsonl) and
[minilm-20261113t141720z-4cfd88.w20261019.json](results/minilm-20261113t141720z-4cfd88.w20261019.json).

| Budget | Student recall [95% CI] | v2_mean | Student minus v2_mean [95% CI] |
|---|---|---|---|
| 12% | 0.9530 [0.923, 0.984] | 0.9666 | −0.0136 [−0.045, +0.025] |
| 15% | 0.9666 [0.941, 0.992] | 0.9767 | −0.0101 [−0.038, +0.021] |
| 20% | 0.9899 [0.973, 1.000] | 1.0000 | −0.0101 [−0.027, 0.000] |

- At 12% the policy recall is the same for both (0.9788); the gap is in disruption, 0.9107 against v2_mean's 0.9467.
- To reach recall 0.95 the student keeps 11.2% of the pass set, v2_mean 10.7%.
- The recall rests on 161 labelled relevant articles in the pass set (97 policy, 64 disruption), so the intervals
  are wide: each includes no difference.
- For now this is a learning report: production layer 2 is Jev, and this result is not used to change it.

