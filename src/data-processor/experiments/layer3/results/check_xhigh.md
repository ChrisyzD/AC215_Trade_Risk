# Check round check_xhigh on 20260921

Check labeller claude-opus-5-5 (xhigh); reference claude-opus-5-5 (medium). Rows: 100 random sample rows, 71 where a variant disagreed with the reference (151 in all).

On the random rows: same class 91.0% (kappa 0.87); same relevant decision 93.0% (kappa 0.86); relevant share 60.0% (reference) and 57.0% (check).

| Variant | Random rows asked | Disagrees with reference | Check sides with variant | with reference | Precision vs reference | vs check | Recall vs reference | vs check |
|---|---|---|---|---|---|---|---|---|
| v1,model=gemini-3.8-flash,thinking=LOW | 100 | 30 | 7 | 23 | 91.8% [84.3%, 98.2%] | 85.2% [75.0%, 93.5%] | 93.3% [86.0%, 98.4%] | 91.2% [83.3%, 98.2%] |
| v4,model=gemini-3.8-flash,thinking=LOW | 100 | 25 | 10 | 15 | 86.4% [77.0%, 94.7%] | 86.4% [76.5%, 94.5%] | 85.0% [75.4%, 93.2%] | 89.5% [81.0%, 96.4%] |
| v2 | 100 | 59 | 8 | 51 | 82.8% [72.5%, 91.5%] | 76.6% [65.2%, 86.2%] | 88.3% [78.9%, 95.9%] | 86.0% [75.9%, 94.4%] |
