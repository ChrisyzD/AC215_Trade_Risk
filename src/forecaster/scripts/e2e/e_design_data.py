"""Data for the design brief: the 'by 15 Nov' history of the case, and other AD/CVD measures open on 4 Sep 2023.

Point-in-time like stage D: the model for Monday t is refitted on weeks whose outcome was known by t.
Run from src/forecaster:  uv run python scripts/e2e/e_design_data.py
"""
import os

import pandas as pd

from trade_risk_forecaster import tracks
from trade_risk_forecaster.hazard import WEEK, HazardModel

os.environ.setdefault("FORECASTER_REGISTRY_DIR", "../measure-registry/data/registry")
CID, BY, AS_OF = "adcvd-701-TA-684", pd.Timestamp("2023-11-15"), pd.Timestamp("2023-09-04")
panel = tracks.load("adcvd")


def models(t):
    train = panel[panel["t"] + WEEK <= t]
    return (HazardModel(c=2.0, groups=("stage", "dur_bins")).fit(train),
            HazardModel(c=2.0, groups=("stage", "dur_bins", "deadline")).fit(train))


print("== by 15 Nov, as seen each Monday (main / second opinion) ==")
case = panel[panel["candidate_id"] == CID].sort_values("t")
for t in case["t"]:
    if t > BY:
        break
    rows = case[case["t"] == t]
    m, d = models(t)
    print(t.date(), rows["stage"].iloc[0], int(rows["weeks_in_stage"].iloc[0]),
          f"{m.p_effective_by(rows, BY)[0]:.0%} / {d.p_effective_by(rows, BY)[0]:.0%}")

print("\n== AD/CVD measures open on 4 Sep 2023 ==")
notices = pd.read_parquet("../measure-registry/data/registry_adcvd/notices.parquet")
cand = pd.read_parquet("../measure-registry/data/registry_adcvd/candidates.parquet").set_index("candidate_id")
m, d = models(AS_OF)
open_ = panel[panel["t"] == AS_OF].copy()
open_["p8"], open_["p8_dl"] = m.p_effective_within(open_, 8), d.p_effective_within(open_, 8)
open_["pby"], open_["pby_dl"] = m.p_effective_by(open_, BY), d.p_effective_by(open_, BY)
for r in open_.sort_values("pby_dl", ascending=False).itertuples():
    nums = set(cand.loc[r.candidate_id, "numbers"])
    titles = notices[notices["numbers"].apply(lambda x: bool(nums & set(x)))].sort_values("publication_date")
    title = titles["title"].iloc[0].split(";")[0] if len(titles) else "?"
    out = (f"effective {r.effective_date.date()}" if pd.notna(r.effective_date)
           else f"terminated {r.terminated_at.date()}" if pd.notna(r.terminated_at) else "open")
    print(f"{r.candidate_id:20} {title[:70]:70} {r.stage:16} wk{r.weeks_in_stage:3} "
          f"8w {r.p8:.0%}/{r.p8_dl:.0%}  15Nov {r.pby:.0%}/{r.pby_dl:.0%}  [{out}]")
