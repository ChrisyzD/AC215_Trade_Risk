# v5,model=gemini-3.7-flash,thinking=LOW minus v5,model=gemini-3.8-flash,thinking=LOW on 20260921 (300 rows, paired)

Same class on 91.3% of rows; same relevant decision on 94.7%.

| Rate | b - a [95% interval] |
|---|---|
| relevant_precision | -1.6 pt [-3.6, -0.2] |
| relevant_recall | -4.9 pt [-9.3, -0.6] |
| relevant_f1 | -3.4 pt [-6.1, -0.9] |
| kept_share | -2.0 pt [-4.3, +0.7] |
| accuracy | -4.3 pt [-7.7, -1.3] |
| policy_precision | -3.7 pt [-7.8, -0.3] |
| policy_recall | -5.3 pt [-10.8, +0.0] |
| disruption_precision | -0.8 pt [-2.2, +0.0] |
| disruption_recall | -6.0 pt [-13.3, +0.0] |
| borderline_precision | -8.7 pt [-16.3, -2.0] |
| borderline_recall | -1.3 pt [-8.0, +5.0] |
| relevant_lost_to_borderline | +4.3 pt [+0.0, +8.8] |
| relevant_lost_to_none | +0.6 pt [-1.9, +3.5] |
| borderline_kept_as_relevant | +1.3 pt [+0.0, +4.2] |
| none_kept_as_relevant | +1.7 pt [+0.0, +5.3] |
