# v5,model=gemini-3.8-flash,thinking=LOW on 20260921

Reference: claude-opus-5-5 (medium). Every number is agreement with that labeller, not accuracy.

Rows: 300 of the simple random sample (0 not asked), 330 judged, not judged: none.

| Rate | Point [95% interval] |
|---|---|
| relevant_precision | 93.5% [89.5%, 97.1%] |
| relevant_recall | 88.9% [83.9%, 93.2%] |
| relevant_f1 | 91.1% [87.4%, 94.1%] |
| kept_share | 51.3% [45.7%, 57.0%] |
| accuracy | 84.0% [79.7%, 88.0%] |
| policy_precision | 95.3% [90.5%, 98.9%] |
| policy_recall | 86.3% [79.3%, 92.7%] |
| disruption_precision | 86.8% [77.5%, 93.8%] |
| disruption_recall | 88.1% [80.0%, 95.2%] |
| borderline_precision | 77.0% [67.1%, 86.0%] |
| borderline_recall | 73.1% [62.6%, 83.8%] |
| relevant_lost_to_borderline | 8.6% [4.7%, 13.2%] |
| relevant_lost_to_none | 2.5% [0.6%, 4.9%] |
| borderline_kept_as_relevant | 9.0% [3.3%, 16.0%] |
| none_kept_as_relevant | 5.0% [0.0%, 11.5%] |

Confusion (rows: reference, columns: layer 3):

| | policy | disruption | borderline | none | unjudged |
|---|---|---|---|---|---|
| policy | 82 | 2 | 10 | 1 | 0 |
| disruption | 1 | 59 | 4 | 3 | 0 |
| borderline | 3 | 4 | 57 | 14 | 0 |
| none | 0 | 3 | 3 | 54 | 0 |

Policy fields on the 82 rows both call relevant policy:

| Field | Same |
|---|---|
| implementers_same | 91.5% |
| implementers_overlap | 100.0% |
| affected_same | 89.0% |
| instrument | 90.2% |
| direction | 93.9% |
| stage | 84.2% |
| evidence | 84.2% |
| effective_date | 98.8% |
| more_measures | 80.5% |
| hs2_overlap | 100.0% |
| hs4_same | 93.9% |
| HS codes given by both / by neither | 33 / 31 |

Disruption fields on the 59 rows both call relevant disruption: disruption_type 66.1%, countries_same 47.5%, chokepoint 89.8%, disruption_status 84.8%.

Borderline type on the 57 rows both call borderline: 93.0%.

By text source: full_text (271 rows): precision 93.9%, recall 90.8%; gkg_card (29 rows): precision 85.7%, recall 60.0%

Cost: {'tokens_in': 3653, 'tokens_cached': 0, 'tokens_out': 165, 'tokens_thought': 1} tokens per call; $0.00670 per call, about $47.03 for 7,000 articles a week. Model versions: gemini-3.8-flash.

Human audit (30 rows, title-only human labels, 23 relevant): reference agrees 76.7%, layer 3 agrees 70.0%.
