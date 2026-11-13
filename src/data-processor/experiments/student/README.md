# The Jev student

A small model trained to imitate layer 2 (Jev, question set `v2_mean`) from the same article fields, using only Jev
answers that are already cached: no new Jev calls. It exists for AC215 milestone 3 (experiment tracking, training on
Vertex AI, a Vertex AI pipeline, a deployed model API with monitoring). **It is a learning exercise: layer 2 in
production stays Jev.** No result here can change layer 2; that needs a new labelled week (`QUESTION_SETS.md`).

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
   student keeps its own log. The result is reported next to v2_mean's numbers on that week and is a learning report:
   it cannot be used to change layer 2.
