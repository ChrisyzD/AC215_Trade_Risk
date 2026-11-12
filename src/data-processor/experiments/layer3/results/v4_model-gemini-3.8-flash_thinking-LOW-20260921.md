# v4,model=gemini-3.8-flash,thinking=LOW on 20260921

Reference: claude-opus-5-5 (medium). Every number is agreement with that labeller, not accuracy.

Rows: 300 of the simple random sample (0 not asked), 330 judged, not judged: none.

| Rate | Point [95% interval] |
|---|---|
| relevant_precision | 91.2% [86.7%, 95.2%] |
| relevant_recall | 90.1% [85.2%, 94.6%] |
| relevant_f1 | 90.7% [87.1%, 93.8%] |
| kept_share | 53.3% [48.0%, 58.7%] |
| accuracy | 85.0% [81.0%, 89.0%] |
| policy_precision | 91.7% [86.1%, 96.6%] |
| policy_recall | 92.6% [86.9%, 97.2%] |
| disruption_precision | 85.9% [76.2%, 93.7%] |
| disruption_recall | 82.1% [72.6%, 91.1%] |
| borderline_precision | 75.3% [65.8%, 84.7%] |
| borderline_recall | 74.4% [64.6%, 84.2%] |
| relevant_lost_to_borderline | 9.3% [5.1%, 14.0%] |
| relevant_lost_to_none | 0.6% [0.0%, 1.9%] |
| borderline_kept_as_relevant | 15.4% [8.2%, 23.9%] |
| none_kept_as_relevant | 3.3% [0.0%, 8.6%] |

Confusion (rows: reference, columns: layer 3):

| | policy | disruption | borderline | none | unjudged |
|---|---|---|---|---|---|
| policy | 88 | 2 | 5 | 0 | 0 |
| disruption | 1 | 55 | 10 | 1 | 0 |
| borderline | 7 | 5 | 58 | 8 | 0 |
| none | 0 | 2 | 4 | 54 | 0 |

Policy fields on the 88 rows both call relevant policy:

| Field | Same |
|---|---|
| implementers_same | 93.2% |
| implementers_overlap | 100.0% |
| affected_same | 90.9% |
| instrument | 88.6% |
| direction | 93.2% |
| stage | 86.4% |
| evidence | 86.4% |
| effective_date | 97.7% |
| more_measures | 85.2% |
| hs2_overlap | 100.0% |
| hs4_same | 94.4% |
| HS codes given by both / by neither | 36 / 33 |

Disruption fields on the 55 rows both call relevant disruption: disruption_type 70.9%, countries_same 50.9%, chokepoint 90.9%, disruption_status 85.5%.

Borderline type on the 58 rows both call borderline: 89.7%.

By text source: full_text (271 rows): precision 90.7%, recall 89.5%; gkg_card (29 rows): precision 100.0%, recall 100.0%

Cost: {'tokens_in': 3618, 'tokens_cached': 0, 'tokens_out': 165, 'tokens_thought': 2} tokens per call; $0.00330 per call, about $23.38 for 7,000 articles a week. Model versions: gemini-3.8-flash.

Human audit (30 rows, title-only human labels, 23 relevant): reference agrees 76.7%, layer 3 agrees 73.3%.
