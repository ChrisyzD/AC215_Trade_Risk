import pandas as pd

from trade_risk_baseline import corpus

US_LOC = "1#United States#US#US#39.828#-98.579#US"
UK_LOC = "1#United Kingdom#UK#UK#54#-4#UK"
GABON_LOC = "1#Gabon#GB#GB#-1#11#GB"
CHINA_LOC = "1#China#CH#CH#35#105#CH"


def row(**over):
    base = dict(
        GKGRECORDID="20261010120000-1", SourceCommonName="x.com",
        DocumentIdentifier="https://x.com/a", Themes="WB_776_TRADE_POLICY", Locations=US_LOC,
        Organizations="", Persons="", AllNames="", Amounts="", V2Tone="1,2,3,4,5,6,7",
        title="US raises tariffs on steel", pub_time=pd.NaT,
        crawl_time=pd.Timestamp("2026-10-10 12:00", tz="UTC"), batch_ts="20261010120000",
    )
    return base | over


def frame(rows):
    return pd.DataFrame([row(**r) for r in rows])


def test_trade_theme_plus_market_is_kept():
    assert len(corpus.select_candidates(frame([{}]))) == 1


def test_non_trade_theme_without_keyword_is_dropped():
    df = frame([{"Themes": "SPORTS;ENTERTAINMENT", "title": "Local team wins final"}])
    assert corpus.select_candidates(df).empty


def test_title_keyword_rescues_a_row_with_no_trade_theme():
    df = frame([{"Themes": "GENERAL_GOVERNMENT", "title": "New anti-dumping duty announced"}])
    assert len(corpus.select_candidates(df)) == 1


def test_trade_story_outside_target_markets_is_dropped():
    df = frame([{"Locations": CHINA_LOC}])
    assert corpus.select_candidates(df).empty


def test_gabon_is_not_the_united_kingdom():
    """FIPS GB is Gabon. A GB-only story must not pass as a UK market story."""
    assert corpus.select_candidates(frame([{"Locations": GABON_LOC}])).empty
    assert len(corpus.select_candidates(frame([{"Locations": UK_LOC}]))) == 1


def test_theme_match_is_exact_not_substring():
    """WB_776_TRADE_POLICYX must not match WB_776_TRADE_POLICY."""
    assert corpus.strong_theme_match(pd.Series(["WB_776_TRADE_POLICYX"])).tolist() == [False]
    assert corpus.strong_theme_match(pd.Series(["WB_776_TRADE_POLICY"])).tolist() == [True]
    assert corpus.strong_theme_match(pd.Series(["A;WB_776_TRADE_POLICY;B"])).tolist() == [True]


def test_missing_themes_do_not_crash():
    assert corpus.strong_theme_match(pd.Series([None, ""])).tolist() == [False, False]


def test_dedupe_keeps_earliest_copy_of_a_syndicated_story():
    df = frame([
        {"GKGRECORDID": "a", "title": "US raises tariffs!", "SourceCommonName": "late.com",
         "crawl_time": pd.Timestamp("2026-10-10 18:00", tz="UTC")},
        {"GKGRECORDID": "b", "title": "US raises tariffs", "SourceCommonName": "early.com",
         "crawl_time": pd.Timestamp("2026-10-10 09:00", tz="UTC")},
    ])
    out = corpus.dedupe(df)
    assert len(out) == 1
    assert out.iloc[0]["SourceCommonName"] == "early.com"


def test_dedupe_keeps_the_same_headline_on_a_different_day():
    df = frame([
        {"GKGRECORDID": "a", "crawl_time": pd.Timestamp("2026-10-10 09:00", tz="UTC")},
        {"GKGRECORDID": "b", "crawl_time": pd.Timestamp("2026-10-11 09:00", tz="UTC")},
    ])
    assert len(corpus.dedupe(df)) == 2


def test_dedupe_drops_untitled_rows():
    assert corpus.dedupe(frame([{"title": ""}])).empty


def test_card_contains_the_identifying_facts():
    card = corpus.build_cards(frame([{
        "Organizations": "ustr;white house", "AllNames": "Donald Trump,12",
        "Amounts": "232,tariffs on steel,100", "Themes": "WB_776_TRADE_POLICY",
    }])).iloc[0]
    assert "US raises tariffs on steel" in card
    assert "WB_776_TRADE_POLICY" in card
    assert "United States" in card
    assert "232 tariffs on steel" in card
    assert "ustr" in card


def test_card_handles_every_field_being_empty():
    card = corpus.build_cards(frame([{
        "Organizations": None, "Persons": None, "AllNames": None, "Amounts": None, "V2Tone": None,
    }])).iloc[0]
    assert "TITLE:" in card and "SOURCE:" in card


def test_sanctions_alone_does_not_qualify_a_row():
    """SANCTIONS was 48% of the first corpus and is mostly geopolitics, not trade policy."""
    df = frame([{"Themes": "SANCTIONS", "title": "UN Security Council extends Darfur sanctions"}])
    assert corpus.select_candidates(df).empty


def test_sanctions_with_a_trade_keyword_does_qualify():
    df = frame([{"Themes": "SANCTIONS", "title": "US waives sanctions and tariffs on Russian oil"}])
    assert len(corpus.select_candidates(df)) == 1


def test_generic_trade_theme_alone_does_not_qualify():
    df = frame([{"Themes": "WB_698_TRADE", "title": "Drug trade crackdown in the capital"}])
    assert corpus.select_candidates(df).empty


def test_strong_and_weak_theme_sets_are_disjoint():
    assert not (corpus.STRONG_TRADE_THEMES & corpus.WEAK_TRADE_THEMES)
