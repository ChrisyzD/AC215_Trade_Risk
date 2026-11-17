# v3,model=gemini-3.8-flash,thinking=LOW on 20260921

Reference: claude-opus-5-5 (medium). Every number is agreement with that labeller, not accuracy.

Rows: 200 of the simple random sample (100 not asked), 200 judged, not judged: {'failed': 130}.

| Rate | Point [95% interval] |
|---|---|
| relevant_precision | 93.7% [88.5%, 97.9%] |
| relevant_recall | 85.6% [78.9%, 91.8%] |
| relevant_f1 | 89.5% [84.8%, 93.6%] |
| kept_share | 47.5% [41.0%, 54.5%] |
| accuracy | 80.5% [75.0%, 86.0%] |
| policy_precision | 94.1% [86.8%, 100.0%] |
| policy_recall | 81.4% [70.6%, 90.2%] |
| disruption_precision | 86.4% [76.2%, 95.3%] |
| disruption_recall | 84.4% [72.9%, 94.9%] |
| borderline_precision | 77.5% [65.2%, 88.5%] |
| borderline_recall | 66.7% [54.0%, 78.6%] |
| relevant_lost_to_borderline | 9.6% [4.5%, 15.4%] |
| relevant_lost_to_none | 4.8% [1.0%, 9.2%] |
| borderline_kept_as_relevant | 8.8% [1.8%, 17.3%] |
| none_kept_as_relevant | 2.6% [0.0%, 8.1%] |

Confusion (rows: reference, columns: layer 3):

| | policy | disruption | borderline | none | unjudged |
|---|---|---|---|---|---|
| policy | 48 | 1 | 6 | 4 | 0 |
| disruption | 2 | 38 | 4 | 1 | 0 |
| borderline | 1 | 4 | 38 | 14 | 0 |
| none | 0 | 1 | 1 | 37 | 0 |

Policy fields on the 48 rows both call relevant policy:

| Field | Same |
|---|---|
| implementers_same | 91.7% |
| implementers_overlap | 100.0% |
| affected_same | 87.5% |
| instrument | 89.6% |
| direction | 93.8% |
| stage | 85.4% |
| evidence | 75.0% |
| effective_date | 97.9% |
| more_measures | 83.3% |
| hs2_overlap | 100.0% |
| hs4_same | 90.5% |
| HS codes given by both / by neither | 21 / 14 |

Disruption fields on the 38 rows both call relevant disruption: disruption_type 65.8%, countries_same 55.3%, chokepoint 92.1%, disruption_status 84.2%.

Borderline type on the 38 rows both call borderline: 89.5%.

By text source: full_text (183 rows): precision 94.3%, recall 85.6%; gkg_card (17 rows): precision 85.7%, recall 85.7%

Cost: {'tokens_in': 3981, 'tokens_cached': 0, 'tokens_out': 153, 'tokens_thought': 0} tokens per call; $0.00360 per call, about $24.92 for 7,000 articles a week. Model versions: gemini-3.8-flash.

Human audit (30 rows, title-only human labels, 23 relevant): reference agrees 76.7%, layer 3 agrees 23.3%.
