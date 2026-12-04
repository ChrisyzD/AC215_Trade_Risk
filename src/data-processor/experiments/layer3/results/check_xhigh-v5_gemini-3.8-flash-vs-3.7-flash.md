# Check round check_xhigh on 20260921

Check labeller claude-opus-5-5 (xhigh); reference claude-opus-5-5 (medium). Rows: 100 random sample rows, 71 where a variant disagreed with the reference (151 in all).

On the random rows: same class 91.0% (kappa 0.87); same relevant decision 93.0% (kappa 0.86); relevant share 60.0% (reference) and 57.0% (check).

| Variant | Random rows asked | Disagrees with reference | Check sides with variant | with reference | Precision vs reference | vs check | Recall vs reference | vs check |
|---|---|---|---|---|---|---|---|---|
| v5,model=gemini-3.8-flash,thinking=LOW | 100 | 26 | 6 | 20 | 91.7% [83.9%, 98.2%] | 85.0% [74.5%, 93.3%] | 91.7% [84.4%, 98.2%] | 89.5% [80.8%, 96.6%] |
| v5,model=gemini-3.7-flash,thinking=LOW | 100 | 33 | 7 | 26 | 91.1% [82.8%, 98.1%] | 85.7% [75.8%, 94.4%] | 85.0% [75.7%, 93.7%] | 84.2% [74.1%, 93.2%] |
