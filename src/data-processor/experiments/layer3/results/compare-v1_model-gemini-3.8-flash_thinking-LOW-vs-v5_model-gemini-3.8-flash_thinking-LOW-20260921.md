# v5,model=gemini-3.8-flash,thinking=LOW minus v1,model=gemini-3.8-flash,thinking=LOW on 20260921 (300 rows, paired)

Same class on 95.3% of rows; same relevant decision on 96.7%.

| Rate | b - a [95% interval] |
|---|---|
| relevant_precision | +2.3 pt [+0.4, +4.8] |
| relevant_recall | -1.2 pt [-4.3, +1.8] |
| relevant_f1 | +0.5 pt [-1.5, +2.5] |
| kept_share | -2.0 pt [-4.0, +0.0] |
| accuracy | +0.0 pt [-2.3, +2.3] |
| policy_precision | +3.4 pt [+0.1, +7.4] |
| policy_recall | +2.1 pt [+0.0, +5.6] |
| disruption_precision | +1.8 pt [-0.8, +5.4] |
| disruption_recall | -4.5 pt [-10.0, +0.0] |
| borderline_precision | -1.1 pt [-6.2, +4.3] |
| borderline_recall | +0.0 pt [-5.8, +6.2] |
| relevant_lost_to_borderline | +0.6 pt [-2.4, +3.5] |
| relevant_lost_to_none | +0.6 pt [-1.3, +2.7] |
| borderline_kept_as_relevant | -3.9 pt [-8.6, +0.0] |
| none_kept_as_relevant | -1.7 pt [-5.5, +0.0] |
