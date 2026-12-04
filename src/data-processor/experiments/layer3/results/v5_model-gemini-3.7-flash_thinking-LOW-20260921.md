# v5,model=gemini-3.7-flash,thinking=LOW on 20260921

Reference: claude-opus-5-5 (medium). Every number is agreement with that labeller, not accuracy.

Rows: 300 of the simple random sample (0 not asked), 330 judged, not judged: none.

| Rate | Point [95% interval] |
|---|---|
| relevant_precision | 91.9% [87.3%, 96.0%] |
| relevant_recall | 84.0% [78.1%, 89.4%] |
| relevant_f1 | 87.7% [83.8%, 91.3%] |
| kept_share | 49.3% [43.7%, 55.3%] |
| accuracy | 79.7% [75.0%, 84.3%] |
| policy_precision | 91.7% [85.7%, 96.7%] |
| policy_recall | 81.0% [72.5%, 88.3%] |
| disruption_precision | 85.9% [76.3%, 93.7%] |
| disruption_recall | 82.1% [72.7%, 90.8%] |
| borderline_precision | 68.3% [58.4%, 77.9%] |
| borderline_recall | 71.8% [61.5%, 82.6%] |
| relevant_lost_to_borderline | 13.0% [7.7%, 18.3%] |
| relevant_lost_to_none | 3.1% [0.6%, 6.0%] |
| borderline_kept_as_relevant | 10.3% [4.1%, 17.8%] |
| none_kept_as_relevant | 6.7% [1.5%, 13.8%] |

Confusion (rows: reference, columns: layer 3):

| | policy | disruption | borderline | none | unjudged |
|---|---|---|---|---|---|
| policy | 77 | 2 | 15 | 1 | 0 |
| disruption | 2 | 55 | 6 | 4 | 0 |
| borderline | 4 | 4 | 56 | 14 | 0 |
| none | 1 | 3 | 5 | 51 | 0 |

Policy fields on the 77 rows both call relevant policy:

| Field | Same |
|---|---|
| implementers_same | 92.2% |
| implementers_overlap | 100.0% |
| affected_same | 87.0% |
| instrument | 90.9% |
| direction | 93.5% |
| stage | 89.6% |
| evidence | 84.4% |
| effective_date | 98.7% |
| more_measures | 83.1% |
| hs2_overlap | 100.0% |
| hs4_same | 97.0% |
| HS codes given by both / by neither | 33 / 32 |

Disruption fields on the 55 rows both call relevant disruption: disruption_type 80.0%, countries_same 43.6%, chokepoint 96.4%, disruption_status 87.3%.

Borderline type on the 56 rows both call borderline: 89.3%.

By text source: full_text (271 rows): precision 92.2%, recall 86.2%; gkg_card (29 rows): precision 83.3%, recall 50.0%

Cost: {'tokens_in': 3653, 'tokens_cached': 0, 'tokens_out': 162, 'tokens_thought': 35} tokens per call; $0.00700 per call, about $48.71 for 7,000 articles a week. Model versions: gemini-3.7-flash.

Human audit (30 rows, title-only human labels, 23 relevant): reference agrees 76.7%, layer 3 agrees 70.0%.
