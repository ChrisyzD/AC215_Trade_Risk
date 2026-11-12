# v1,model=gemini-3.8-flash,thinking=LOW minus v2 on 20260921 (300 rows, paired)

Same class on 74.7% of rows; same relevant decision on 82.3%.

| Rate | b - a [95% interval] |
|---|---|
| relevant_precision | +13.4 pt [+8.3, +18.9] |
| relevant_recall | +1.2 pt [-3.9, +6.5] |
| relevant_f1 | +7.7 pt [+3.6, +11.8] |
| kept_share | -8.3 pt [-13.3, -4.0] |
| accuracy | +11.0 pt [+5.3, +16.3] |
| policy_precision | +22.1 pt [+14.7, +28.8] |
| policy_recall | -8.4 pt [-15.3, -1.8] |
| disruption_precision | +3.6 pt [-4.8, +11.8] |
| disruption_recall | +20.9 pt [+12.1, +31.0] |
| borderline_precision | +9.1 pt [-0.8, +19.7] |
| borderline_recall | +10.3 pt [+0.0, +20.8] |
| relevant_lost_to_borderline | -0.6 pt [-5.3, +3.8] |
| relevant_lost_to_none | -0.6 pt [-3.9, +2.5] |
| borderline_kept_as_relevant | -16.7 pt [-26.6, -7.5] |
| none_kept_as_relevant | -23.3 pt [-35.7, -10.6] |
