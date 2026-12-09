"""The labelling round's script (scripts/reading_labels.py): how the sample is drawn inside a stratum, what makes a
label unusable, and when two labels of a document differ. No archive and no model."""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import reading_labels as rl  # noqa: E402

TEXT = """Document fr:2026-00001
Title: Imposing Duties on Widgets
Published: July 20, 2026

The additional duty is 25 percent ad valorem on products of China, effective August 22, 2026. Goods subject to the
zero tariff are listed in Annex IV. Comments are due September 8, 2026.
Annex II: 0101.21.00 0101.29.00 0102.21.00 9903.01.25 0201.10.05 0201.10.10. Annex IV: 7206.10.00 7206.90.00."""

M = {"doc_id": "fr:2026-00001", "file": "docs/fr_2026-00001.txt", "set": "test"}


def label(**over) -> dict:
    base = {
        "doc_id": "fr:2026-00001", "guideline": "v1", "all_partners": {"value": False, "quote": ""},
        "countries": [{"country": "CN", "role": "subject", "quote": "products of China"}],
        "goods_lists": [
            {"role": "exempt", "under_heading": "", "where": "Annex II", "what": "Annex II", "count": 5,
             "count_exact": True, "first_code": "0101.21.00", "last_code": "0201.10.10",
             "codes": ["0101.21.00", "0101.29.00", "0102.21.00", "0201.10.05", "0201.10.10"]},
            {"role": "covered", "under_heading": "", "where": "Annex IV", "what": "zero tariff are listed in Annex IV",
             "count": 2, "count_exact": True, "first_code": "7206.10.00", "last_code": "7206.90.00",
             "codes": ["7206.10.00", "7206.90.00"]}],
        "rates": [{"rate_percent": 25, "applies_to": "products of China", "applies_to_kind": "country", "status": "sets",
                   "rows": None, "quote": "The additional duty is 25 percent ad valorem"},
                  {"rate_percent": 0, "applies_to": "Annex IV", "applies_to_kind": "product", "status": "sets",
                   "rows": None, "quote": "subject to the zero tariff"}],
        "dates": [{"kind": "effective", "date": "2026-08-22", "what": "the duty starts", "quote": "effective August 22, 2026"},
                  {"kind": "comments_close", "date": "2026-09-08", "what": "comments", "quote": "Comments are due September 8, 2026"}],
        "unsure": [], "notes": ""}
    return {**base, **over}


def test_pick_takes_from_every_kind_first_and_is_the_same_each_time():
    groups = {"proposal": [f"p{i:03}" for i in range(200)], "passed": [f"d{i:03}" for i in range(60)],
              "ended": ["e1", "e2", "e3"], "in_force": ["o1"]}
    got = rl.pick(groups, 10, random.Random("seed"))
    assert got == rl.pick(groups, 10, random.Random("seed"))
    assert len(got) == len(set(got)) == 10
    assert "o1" in got and sum(x.startswith("e") for x in got) >= 2          # two of each kind that has two
    assert sum(x.startswith("p") for x in got) >= 2 and sum(x.startswith("d") for x in got) >= 2
    small = rl.pick(groups, 3, random.Random("seed"))                        # under 8: one a kind, smallest first
    assert len(small) == 3 and "o1" in small and sum(x.startswith("e") for x in small) == 1
    assert sorted(rl.pick({"a": ["x", "y"]}, 5, random.Random("seed"))) == ["x", "y"]     # no more than there is
    assert groups["in_force"] == ["o1"] and len(groups["proposal"]) == 200  # the pools are not touched


def test_a_good_label_has_no_problems_and_a_zero_rate_is_a_rate():
    err, warn = rl.problems(label(), M, TEXT)
    assert err == [] and warn == []
    assert 0.0 in rl.values(label(), TEXT)["rates"]
    assert rl.values(label(), TEXT)["covered"] == {"7206.10", "7206.90"}


def test_problems_name_what_makes_a_label_unusable():
    def errors(**over):
        return rl.problems(label(**over), M, TEXT)[0]

    assert rl.problems(None, M, TEXT)[0] == ["not a JSON object"]
    assert any("guideline" in e for e in errors(guideline="v0"))
    assert any("doc_id" in e for e in errors(doc_id="fr:2026-00002"))
    assert any("rates is not a list" in e for e in errors(rates=None))
    assert any("United States" in e for e in errors(countries=[{"country": "US", "role": "subject", "quote": "x"}]))
    assert any("status" in e for e in errors(rates=[{**label()["rates"][0], "status": "mentions"}]))
    assert any("YYYY-MM-DD" in e for e in errors(dates=[{**label()["dates"][0], "date": "August 22, 2026"}]))
    assert any("kind" in e for e in errors(dates=[{**label()["dates"][0], "kind": "start"}]))
    g = label()["goods_lists"][0]
    assert any("chapter 99" in e for e in errors(goods_lists=[{**g, "first_code": "9903.01.25"}]))
    assert any("not in the document" in e for e in errors(goods_lists=[{**g, "last_code": "0303.11.00"}]))
    assert any("written out" in e for e in errors(goods_lists=[{**g, "codes": g["codes"][:3]}]))
    # what a person looks at, and the label still stands
    err, warn = rl.problems(label(rates=[{**label()["rates"][0], "quote": "a duty of 30 percent"}],
                                  dates=[{**label()["dates"][0], "date": "2026-08-23"}]), M, TEXT)
    assert err == [] and len(warn) == 2


def test_two_labels_differ_only_in_what_is_scored():
    a = label()
    same = label(rates=[{**r, "applies_to": "other words", "quote": "other quote"} for r in a["rates"]], notes="x",
                 unsure=[{"field": "rates", "value": "0", "why": "?"}])
    assert rl.differences(a, same, TEXT) == {}
    b = label(goods_lists=[a["goods_lists"][0], {**a["goods_lists"][1], "role": "exempt"}],
              rates=a["rates"][:1], dates=[a["dates"][0], {**a["dates"][1], "kind": "other"}])
    d = rl.differences(a, b, TEXT)
    assert set(d) == {"covered", "exempt", "rates", "dates"}
    assert d["covered"] == {"only_a": ["7206.10", "7206.90"], "only_b": []}
    assert d["rates"] == {"only_a": [0.0], "only_b": []}
    assert d["dates"] == {"only_a": ["comments_close 2026-09-08"], "only_b": ["other 2026-09-08"]}


def test_agree_counts_the_fields_two_labels_differ_in(tmp_path, capsys):
    import json
    from types import SimpleNamespace

    from trade_risk_registry.official import reading as rd

    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "fr_2026-00001.txt").write_text(TEXT, encoding="utf-8")
    (tmp_path / "manifest.json").write_text(json.dumps([{**M, "sha256": rd.sha(TEXT)}]), encoding="utf-8")
    a = label()
    for sub, lab in (("a", a), ("b", label(rates=a["rates"][:1], dates=a["dates"][:1]))):
        (tmp_path / "out" / sub).mkdir(parents=True)
        (tmp_path / "out" / sub / "fr_2026-00001.json").write_text(json.dumps(lab), encoding="utf-8")
    rl.cmd_agree(SimpleNamespace(dir=str(tmp_path)))
    said = json.loads(capsys.readouterr().out)
    assert said["differ"] == 1 and said["differ_by_field"] == {"rates": 1, "dates": 1}
    assert set(json.loads((tmp_path / "disagreements.json").read_text())["fr:2026-00001"]["differences"]) == {"rates", "dates"}


def test_a_third_readings_brief_counts_as_a_third_reading():
    import re

    want = re.compile(r"/DIR/out/([abc])/([^\s\"'`]+?)\.json")
    assert rl.reading_of("Write your label to: /DIR/out/b/fr_1.json", want) == ("b", "fr_1")
    third = "First label: /DIR/out/a/fr_1.json\nSecond label: /DIR/out/b/fr_1.json\nWrite to: /DIR/out/c/fr_1.json"
    assert rl.reading_of(third, want) == ("c", "fr_1")
