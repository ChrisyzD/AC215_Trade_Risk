import pandas as pd
import pytest

from trade_risk_registry import adcvd
from trade_risk_registry.quarantine import QuarantineError

AFF_FINAL = """[Investigation Nos. 701-TA-592 and 731-TA-1400 (Final)]
Plastic Decorative Ribbon From China
Determinations
    the Commission determines that an industry in the United States is materially
injured by reason of imports of plastic decorative ribbon from China.
Background
    The Commission instituted these investigations..."""

NEG_FINAL = """[Investigation Nos. 701-TA-578 and 731-TA-1368 (Final)]
100- to 150-Seat Large Civil Aircraft From Canada; Determinations
    determines that an industry in the United States is not materially injured
or threatened with material injury by reason of imports from Canada.
Background
    ... a reasonable indication was found earlier ..."""

NEG_PRELIM = """[Investigation No. 731-TA-1500 (Preliminary)]
Widgets From Mars; Determination
    determines that there is no reasonable indication that an industry is materially injured.
Background"""


def test_expand_numbers_handles_ranges_short_suffixes_and_lists():
    assert adcvd.expand_numbers("701-TA-593-594 and 731-TA-1401-1403") == [
        "701-TA-593", "701-TA-594", "731-TA-1401", "731-TA-1402", "731-TA-1403"]
    assert adcvd.expand_numbers("731-TA-1397-98") == ["731-TA-1397", "731-TA-1398"]
    assert adcvd.expand_numbers("731-TA-1349, 1352, and 1357") == ["731-TA-1349", "731-TA-1352", "731-TA-1357"]


def test_negative_phrase_containing_threat_wording_is_negative():
    assert adcvd.determination_outcome(AFF_FINAL) == "affirmative"
    assert adcvd.determination_outcome(NEG_FINAL) == "negative"  # "threatened with material injury" sits inside "not"
    assert adcvd.determination_outcome(NEG_PRELIM) == "negative"
    mixed = AFF_FINAL.replace("Background", "and is not materially injured by imports from Vietnam.\nBackground")
    assert adcvd.determination_outcome(mixed) == "mixed"


def _notices(rows):
    return pd.DataFrame(rows, columns=["document_number", "publication_date", "title", "phase", "numbers", "kind",
                                       "outcome", "evidence"])


def test_cases_join_numbers_and_settle_effective_or_terminated():
    n = _notices([
        ("d1", "2019-01-07", "A From X; Institution", "preliminary", ["701-TA-1", "731-TA-1"], "institution", None, ""),
        ("d2", "2019-02-20", "A From X", "preliminary", ["701-TA-1", "731-TA-1"], "determination", "affirmative", ""),
        ("d3", "2019-11-04", "A From X", "final", ["731-TA-1"], "determination", "affirmative", ""),
        ("e1", "2019-03-04", "B From Y; Institution", "preliminary", ["731-TA-9", "731-TA-10"], "institution", None,
         ""),
        ("e2", "2019-04-15", "B From Y", "preliminary", ["731-TA-9"], "determination", "negative", ""),
        ("e3", "2019-05-06", "B From Y; Termination", "final", ["731-TA-10"], "termination", None, ""),
    ])
    cand, ev = adcvd.stage_events(n)
    status = dict(zip(cand["candidate_id"], cand["status"], strict=True))
    assert status == {"adcvd-701-TA-1": "effective", "adcvd-731-TA-10": "terminated"}
    eff = ev[(ev["candidate_id"] == "adcvd-701-TA-1") & (ev["stage"] == "scheduled_effective")]
    assert eff["date"].tolist() == ["2019-11-04"]
    term = ev[(ev["candidate_id"] == "adcvd-731-TA-10") & (ev["stage"] == "terminated")]
    assert term["date"].tolist() == ["2019-05-06"]  # the last open number closed then
    assert dict(zip(cand["candidate_id"], cand["instrument"], strict=True))["adcvd-701-TA-1"] == "ad+cvd"


def test_parse_refuses_sealed_period(tmp_path):
    import json
    (tmp_path / "itc").mkdir()
    (tmp_path / "text").mkdir()
    doc = {"document_number": "2025-00001", "publication_date": "2025-01-02", "title": "A From X"}
    (tmp_path / "itc" / "2025H1_p1.json").write_text(json.dumps({"response": {"results": [doc]}}))
    (tmp_path / "text" / "2025-00001.txt").write_text(AFF_FINAL)
    with pytest.raises(QuarantineError):
        adcvd.parse_notices(tmp_path)


def test_determinations_title_is_not_a_termination():
    assert adcvd.notice_kind("Paper Plates From China, Thailand, and Vietnam; Determinations", "") == "determination"
    assert adcvd.notice_kind("Melamine From Qatar; Termination of Investigation", "") == "termination"


def test_materially_retarded_is_affirmative():
    text = AFF_FINAL.replace("is materially\ninjured", "the establishment of an industry is materially retarded")
    assert adcvd.determination_outcome(text) == "affirmative"
