# v4,model=gemini-3.8-flash,thinking=LOW on 20260928

Reference: claude-opus-5-5 (xhigh). Every number is agreement with that labeller, not accuracy.

Rows: 300 of the simple random sample (0 not asked), 317 judged, not judged: none.

| Rate | Point [95% interval] |
|---|---|
| relevant_precision | 88.2% [83.1%, 92.9%] |
| relevant_recall | 86.7% [81.6%, 91.5%] |
| relevant_f1 | 87.5% [83.7%, 90.8%] |
| kept_share | 56.7% [51.3%, 62.0%] |
| accuracy | 78.7% [74.0%, 83.3%] |
| policy_precision | 90.9% [84.3%, 96.4%] |
| policy_recall | 85.7% [79.3%, 92.2%] |
| disruption_precision | 71.8% [61.9%, 81.5%] |
| disruption_recall | 75.0% [64.6%, 84.9%] |
| borderline_precision | 79.4% [69.3%, 88.7%] |
| borderline_recall | 64.1% [53.0%, 74.2%] |
| relevant_lost_to_borderline | 7.5% [3.9%, 11.4%] |
| relevant_lost_to_none | 5.8% [2.4%, 9.3%] |
| borderline_kept_as_relevant | 20.5% [11.7%, 30.1%] |
| none_kept_as_relevant | 8.2% [1.8%, 16.7%] |

Confusion (rows: reference, columns: layer 3):

| | policy | disruption | borderline | none | unjudged |
|---|---|---|---|---|---|
| policy | 90 | 7 | 5 | 3 | 0 |
| disruption | 2 | 51 | 8 | 7 | 0 |
| borderline | 5 | 11 | 50 | 12 | 0 |
| none | 2 | 2 | 0 | 45 | 0 |

Policy fields on the 90 rows both call relevant policy:

| Field | Same |
|---|---|
| implementers_same | 94.4% |
| implementers_overlap | 98.9% |
| affected_same | 75.6% |
| instrument | 78.9% |
| direction | 88.9% |
| stage | 88.9% |
| evidence | 75.6% |
| effective_date | 93.3% |
| more_measures | 86.7% |
| hs2_overlap | 100.0% |
| hs4_same | 90.6% |
| HS codes given by both / by neither | 53 / 31 |

Disruption fields on the 51 rows both call relevant disruption: disruption_type 74.5%, countries_same 62.7%, chokepoint 96.1%, disruption_status 90.2%.

Borderline type on the 50 rows both call borderline: 86.0%.

By text source: full_text (263 rows): precision 88.5%, recall 89.0%; gkg_card (37 rows): precision 85.7%, recall 66.7%

Cost: {'tokens_in': 3561, 'tokens_cached': 0, 'tokens_out': 164, 'tokens_thought': 0} tokens per call; $0.00330 per call, about $23.01 for 7,000 articles a week. Model versions: gemini-3.8-flash.

Human audit (18 rows, title-only human labels, 13 relevant): reference agrees 94.4%, layer 3 agrees 88.9%.
