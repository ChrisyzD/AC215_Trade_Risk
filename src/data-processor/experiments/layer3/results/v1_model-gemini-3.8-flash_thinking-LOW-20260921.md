# v1,model=gemini-3.8-flash,thinking=LOW on 20260921

Reference: claude-opus-5-5 (medium). Every number is agreement with that labeller, not accuracy.

Rows: 300 of the simple random sample (0 not asked), 330 judged, not judged: none.

| Rate | Point [95% interval] |
|---|---|
| relevant_precision | 91.2% [86.8%, 95.1%] |
| relevant_recall | 90.1% [85.4%, 94.3%] |
| relevant_f1 | 90.7% [87.1%, 93.8%] |
| kept_share | 53.3% [47.7%, 59.0%] |
| accuracy | 84.0% [80.0%, 88.0%] |
| policy_precision | 92.0% [86.1%, 97.4%] |
| policy_recall | 84.2% [76.6%, 91.5%] |
| disruption_precision | 84.9% [75.9%, 92.9%] |
| disruption_recall | 92.5% [85.5%, 98.4%] |
| borderline_precision | 78.1% [68.8%, 87.0%] |
| borderline_recall | 73.1% [62.3%, 83.5%] |
| relevant_lost_to_borderline | 8.0% [4.0%, 12.2%] |
| relevant_lost_to_none | 1.8% [0.0%, 4.2%] |
| borderline_kept_as_relevant | 12.8% [6.2%, 21.1%] |
| none_kept_as_relevant | 6.7% [1.6%, 13.6%] |

Confusion (rows: reference, columns: layer 3):

| | policy | disruption | borderline | none | unjudged |
|---|---|---|---|---|---|
| policy | 80 | 2 | 12 | 1 | 0 |
| disruption | 2 | 62 | 1 | 2 | 0 |
| borderline | 5 | 5 | 57 | 11 | 0 |
| none | 0 | 4 | 3 | 53 | 0 |

Policy fields on the 80 rows both call relevant policy:

| Field | Same |
|---|---|
| implementers_same | 91.2% |
| implementers_overlap | 100.0% |
| affected_same | 91.2% |
| instrument | 90.0% |
| direction | 93.8% |
| stage | 83.8% |
| evidence | 85.0% |
| effective_date | 97.5% |
| more_measures | 77.5% |
| hs2_overlap | 100.0% |
| hs4_same | 94.1% |
| HS codes given by both / by neither | 34 / 32 |

Disruption fields on the 62 rows both call relevant disruption: disruption_type 67.7%, countries_same 51.6%, chokepoint 93.5%, disruption_status 85.5%.

Borderline type on the 57 rows both call borderline: 82.5%.

By text source: full_text (271 rows): precision 91.5%, recall 92.1%; gkg_card (29 rows): precision 85.7%, recall 60.0%

Cost: {'tokens_in': 3498, 'tokens_cached': 0, 'tokens_out': 164, 'tokens_thought': 0} tokens per call; $0.00320 per call, about $22.66 for 7,000 articles a week. Model versions: gemini-3.8-flash.

Human audit (30 rows, title-only human labels, 23 relevant): reference agrees 76.7%, layer 3 agrees 76.7%.
