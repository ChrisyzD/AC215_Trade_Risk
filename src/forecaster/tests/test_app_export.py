import numpy as np
import pandas as pd
import pytest

from trade_risk_forecaster import app_export as ax
from trade_risk_forecaster import baselines as bl
from trade_risk_forecaster.hazard import HazardModel


def test_countries_and_product_from_itc_titles():
    seg = ax._segment("Gas Powered Pressure Washers From China and Vietnam; Institution of Antidumping ...")
    assert seg == "Gas Powered Pressure Washers From China and Vietnam"
    assert ax._product(seg) == "gas powered pressure washers"
    assert [c["code"] for c in ax._countries("China and Vietnam")] == ["CN", "VN"]
    assert [c["code"] for c in ax._countries("Bosnia and Herzegovina, Trinidad and Tobago, and the Netherlands")] == [
        "BA", "TT", "NL"]
    assert ax._countries("the United Kingdom")[0] == {"code": "GB", "name": "the United Kingdom"}
    assert ax._product("Certain PET Resin From Canada") == "PET resin"


def test_case_facts_read_hts_numbers_petition_date_and_deadline(tmp_path):
    notices = pd.DataFrame([{
        "document_number": "2022-1", "publication_date": "2023-01-06", "kind": "institution", "phase": "preliminary",
        "title": "Widgets From Vietnam; Institution of Antidumping Duty Investigation", "numbers": ["731-TA-1"],
        "outcome": None}])
    (tmp_path / "2022-1.txt").write_text(
        "imports of widgets from Vietnam, provided for in statistical reporting\nnumbers 8424.30.9000 and "
        "8424.90.9040 of the HTS. ... must reach a preliminary determination in antidumping duty investigations "
        "in 45 days, or in this case by February 13, 2023. ... DATES: December 30, 2022.")
    f = ax.case_facts("adcvd-731-TA-1", ["731-TA-1"], notices, tmp_path)
    assert f["hs"] == ["8424"] and f["petition_date"] == "2022-12-30" and f["prelim_due"] == "2023-02-13"
    assert f["countries"] == [{"code": "VN", "name": "Vietnam"}]


def _panel(n=40, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n):
        start = pd.Timestamp("2018-01-01") + pd.Timedelta(weeks=int(rng.integers(0, 300)))
        cid = f"adcvd-{i}"
        rows.append({"candidate_id": cid, "stage": "itc_instituted", "date": start, "available_at": pd.Timestamp(start, tz="UTC")})
        fp = start + pd.Timedelta(weeks=int(rng.integers(8, 20)))
        rows.append({"candidate_id": cid, "stage": "itc_final_phase", "date": fp, "available_at": pd.Timestamp(fp, tz="UTC")})
        if i % 4:
            eff = fp + pd.Timedelta(weeks=int(rng.integers(10, 25)))
            rows.append({"candidate_id": cid, "stage": "scheduled_effective", "date": eff,
                         "available_at": pd.Timestamp(eff, tz="UTC")})
    ev = pd.DataFrame(rows)
    p = bl.build_panel(ev, ev["candidate_id"].unique().tolist(), end=pd.Timestamp("2025-01-01"),
                       doc_stages=["itc_instituted", "itc_final_phase"])
    return p.assign(instrument="adcvd")


def test_forecasts_are_out_of_fold_and_cumulative():
    panel = _panel()
    oof, folds = ax.forecasts(panel)
    assert set(oof["fold"]) <= set(ax.YEARS)
    assert (oof["t"].dt.year == oof["fold"]).all()
    for y, f in folds.items():
        train = panel[panel["t"] + pd.Timedelta(days=7) <= pd.Timestamp(f"{y}-01-01")]
        assert f["train_rows"] == len(train)
    m = np.stack(oof["cif_main"].to_numpy())
    assert m.shape[1] == ax.HORIZON_WEEKS + 1 and (m[:, 0] == 0).all()
    assert (np.diff(m, axis=1) >= -1e-9).all() and (m <= 1).all()


def test_cif_matrix_matches_p_effective_within():
    panel = _panel()
    model = HazardModel(c=2.0, groups=("stage", "dur_bins")).fit(panel[panel["t"] < "2022-01-01"])
    rows = panel[panel["t"] >= "2022-01-01"].head(20)
    cif = ax._cif_matrix(model, rows, 10)
    assert cif[:, 8] == pytest.approx(model.p_effective_within(rows, 8), abs=1e-12)


def test_stage_pattern_is_piecewise_and_merges_equal_bins():
    panel = _panel()
    model = HazardModel(c=2.0, groups=("stage", "dur_bins")).fit(panel)
    pat = ax.stage_pattern(model, panel)
    for bands in pat.values():
        assert bands[0]["from_week"] == 0 and bands[-1]["to_week"] is None
        assert all(a["to_week"] == b["from_week"] for a, b in zip(bands, bands[1:]))
        assert all(ax._shown(a["weekly"]) != ax._shown(b["weekly"]) for a, b in zip(bands, bands[1:]))
