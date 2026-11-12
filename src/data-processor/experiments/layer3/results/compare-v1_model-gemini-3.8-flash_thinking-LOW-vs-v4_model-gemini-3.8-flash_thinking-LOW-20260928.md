# v4,model=gemini-3.8-flash,thinking=LOW minus v1,model=gemini-3.8-flash,thinking=LOW on 20260928 (300 rows, paired)

Same class on 90.0% of rows; same relevant decision on 92.3%.

| Rate | b - a [95% interval] |
|---|---|
| relevant_precision | -0.2 pt [-4.4, +3.5] |
| relevant_recall | -1.7 pt [-5.2, +1.2] |
| relevant_f1 | -1.0 pt [-4.0, +1.5] |
| kept_share | -1.0 pt [-4.3, +2.0] |
| accuracy | +1.3 pt [-2.0, +4.7] |
| policy_precision | +0.9 pt [-3.8, +5.7] |
| policy_recall | +0.0 pt [-3.9, +3.9] |
| disruption_precision | +2.0 pt [-4.5, +8.7] |
| disruption_recall | +0.0 pt [-7.1, +6.6] |
| borderline_precision | -1.0 pt [-8.2, +6.3] |
| borderline_recall | +6.4 pt [-2.5, +16.1] |
| relevant_lost_to_borderline | +1.7 pt [-0.6, +4.6] |
| relevant_lost_to_none | +0.0 pt [-2.2, +2.3] |
| borderline_kept_as_relevant | -2.6 pt [-11.5, +6.6] |
| none_kept_as_relevant | +4.1 pt [+0.0, +10.3] |
