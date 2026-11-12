# v1,model=gemini-3.8-flash,thinking=LOW on 20260928

Reference: claude-opus-5-5 (xhigh). Every number is agreement with that labeller, not accuracy.

Rows: 300 of the simple random sample (0 not asked), 317 judged, not judged: none.

| Rate | Point [95% interval] |
|---|---|
| relevant_precision | 88.4% [83.7%, 93.1%] |
| relevant_recall | 88.4% [83.9%, 93.0%] |
| relevant_f1 | 88.4% [84.9%, 91.8%] |
| kept_share | 57.7% [52.0%, 63.0%] |
| accuracy | 77.3% [72.7%, 82.0%] |
| policy_precision | 90.0% [83.5%, 95.9%] |
| policy_recall | 85.7% [79.1%, 92.2%] |
| disruption_precision | 69.9% [60.0%, 79.5%] |
| disruption_recall | 75.0% [64.3%, 85.1%] |
| borderline_precision | 80.4% [69.5%, 90.2%] |
| borderline_recall | 57.7% [45.9%, 68.2%] |
| relevant_lost_to_borderline | 5.8% [2.7%, 9.1%] |
| relevant_lost_to_none | 5.8% [2.4%, 9.5%] |
| borderline_kept_as_relevant | 23.1% [14.3%, 32.5%] |
| none_kept_as_relevant | 4.1% [0.0%, 10.9%] |

Confusion (rows: reference, columns: layer 3):

| | policy | disruption | borderline | none | unjudged |
|---|---|---|---|---|---|
| policy | 90 | 10 | 4 | 1 | 0 |
| disruption | 2 | 51 | 6 | 9 | 0 |
| borderline | 7 | 11 | 45 | 15 | 0 |
| none | 1 | 1 | 1 | 46 | 0 |

Policy fields on the 90 rows both call relevant policy:

| Field | Same |
|---|---|
| implementers_same | 93.3% |
| implementers_overlap | 98.9% |
| affected_same | 77.8% |
| instrument | 82.2% |
| direction | 92.2% |
| stage | 92.2% |
| evidence | 70.0% |
| effective_date | 88.9% |
| more_measures | 86.7% |
| hs2_overlap | 100.0% |
| hs4_same | 88.9% |
| HS codes given by both / by neither | 54 / 29 |

Disruption fields on the 51 rows both call relevant disruption: disruption_type 78.4%, countries_same 58.8%, chokepoint 96.1%, disruption_status 88.2%.

Borderline type on the 45 rows both call borderline: 80.0%.

By text source: full_text (263 rows): precision 88.0%, recall 90.3%; gkg_card (37 rows): precision 92.9%, recall 72.2%

Cost: {'tokens_in': 3441, 'tokens_cached': 0, 'tokens_out': 164, 'tokens_thought': 0} tokens per call; $0.00320 per call, about $22.38 for 7,000 articles a week. Model versions: gemini-3.8-flash.

Human audit (18 rows, title-only human labels, 13 relevant): reference agrees 94.4%, layer 3 agrees 88.9%.
