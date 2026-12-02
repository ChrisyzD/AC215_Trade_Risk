# v1,model=gemini-3.8-flash,thinking=LOW,repeat on 20260921

Reference: claude-opus-5-5 (medium). Every number is agreement with that labeller, not accuracy.

Rows: 300 of the simple random sample (0 not asked), 330 judged, not judged: none.

| Rate | Point [95% interval] |
|---|---|
| relevant_precision | 91.2% [86.8%, 95.0%] |
| relevant_recall | 90.1% [85.4%, 94.2%] |
| relevant_f1 | 90.7% [87.3%, 93.6%] |
| kept_share | 53.3% [47.7%, 59.0%] |
| accuracy | 83.0% [79.0%, 87.3%] |
| policy_precision | 92.0% [85.9%, 97.6%] |
| policy_recall | 84.2% [76.9%, 90.9%] |
| disruption_precision | 84.9% [75.8%, 92.0%] |
| disruption_recall | 92.5% [85.9%, 98.5%] |
| borderline_precision | 77.5% [67.7%, 86.3%] |
| borderline_recall | 70.5% [59.3%, 80.8%] |
| relevant_lost_to_borderline | 8.0% [4.3%, 12.3%] |
| relevant_lost_to_none | 1.8% [0.0%, 4.2%] |
| borderline_kept_as_relevant | 11.5% [5.2%, 19.2%] |
| none_kept_as_relevant | 8.3% [1.8%, 16.4%] |

Confusion (rows: reference, columns: layer 3):

| | policy | disruption | borderline | none | unjudged |
|---|---|---|---|---|---|
| policy | 80 | 2 | 12 | 1 | 0 |
| disruption | 2 | 62 | 1 | 2 | 0 |
| borderline | 5 | 4 | 55 | 14 | 0 |
| none | 0 | 5 | 3 | 52 | 0 |

Policy fields on the 80 rows both call relevant policy:

| Field | Same |
|---|---|
| implementers_same | 92.5% |
| implementers_overlap | 100.0% |
| affected_same | 88.8% |
| instrument | 88.8% |
| direction | 93.8% |
| stage | 81.2% |
| evidence | 78.8% |
| effective_date | 96.2% |
| more_measures | 80.0% |
| hs2_overlap | 100.0% |
| hs4_same | 91.2% |
| HS codes given by both / by neither | 34 / 31 |

Disruption fields on the 62 rows both call relevant disruption: disruption_type 67.7%, countries_same 48.4%, chokepoint 91.9%, disruption_status 88.7%.

Borderline type on the 55 rows both call borderline: 87.3%.

By text source: full_text (271 rows): precision 91.6%, recall 93.4%; gkg_card (29 rows): precision 80.0%, recall 40.0%

Cost: {'tokens_in': 3498, 'tokens_cached': 0, 'tokens_out': 163, 'tokens_thought': 0} tokens per call; $0.00650 per call, about $45.30 for 7,000 articles a week. Model versions: gemini-3.8-flash.

Human audit (30 rows, title-only human labels, 23 relevant): reference agrees 76.7%, layer 3 agrees 73.3%.
