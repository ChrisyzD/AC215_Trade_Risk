"""The archived rule grouping (baselines/rules_v2.py): the same-event decisions it made through milestone 4.

Moved from test_stories.py when membership moved to the event-clustering task's BGE output (v2/storylines.py).
"""


def test_storylines_link_stages_and_keep_the_event_ids_contract():
    from trade_risk_api.baselines import rules_v2 as storylines

    def s(i, title, stage, t, **kw):
        return {"id": i, "title": title, "summary": "", "category": "policy", "implementers": ["US"],
                "affected": ["CN"], "instrument": "import_barrier", "stage": stage, "source": "x", "url": "u",
                "crawl_time": f"2026-09-2{t}T00:00:00+00:00", **kw}

    L = storylines.build([s("a", "US weighs duties on Chinese plywood imports", "proposal", 1),
                          s("b", "US weighs new duties on Chinese plywood", "proposal", 2),
                          s("c", "US imposes duties on Chinese plywood imports", "passed", 3),
                          s("d", "Brazil cuts coffee export tax", "passed", 3, implementers=["BR"], affected=["ALL"],
                            instrument="export_barrier")])
    assert len(L.events) == 3 and len(L.lines) == 2 and len(L.relations()) == 1
    rows = L.assignments("run-1")
    assert {r["model_mention_id"] for r in rows} == {"a:m00", "b:m00", "c:m00", "d:m00"}
    ab = {r["canonical_event_id"] for r in rows if r["article_id"] in "ab"}
    assert len(ab) == 1 and next(iter(ab)).startswith("ev-") and len(next(iter(ab))) == 15
    assert [e["stage"] for e in L.summary(L.of_story["a"])["events"]] == ["proposal", "passed"]


def _story(i, title, hour, **kw):
    day, h = divmod(hour, 24)
    return {"id": i, "title": title, "summary": "", "source": "x", "url": "u", "stage": "ongoing",
            "crawl_time": f"2026-09-{20 + day:02d}T{h:02d}:00:00+00:00", **kw}


def test_a_storyline_follows_a_chokepoint_through_reports_that_share_no_words():
    """Three reports of one crisis in different words are three events and one storyline; a report on the same strait
    after the thread has gone quiet starts another; another strait is never joined."""
    from trade_risk_api.baselines import rules_v2 as storylines

    def d(i, title, hour, cp="hormuz"):
        return _story(i, title, hour, category="disruption", chokepoint=cp, disruption_countries=["IR"])

    L = storylines.build([d("a", "Tanker struck by three projectiles off Khasab", 0),
                          d("b", "Trump vows retaliation against Tehran", 1),
                          d("c", "Brent crude jumps as Gulf escalation rattles markets", 2),
                          d("r", "Houthi missile lands near container ship", 2, cp="red_sea_bab_el_mandeb"),
                          d("z", "Insurers reprice Gulf cover months into standoff", 2 + 24 * 4)])
    assert len(L.events) == 5
    assert L.of_story["a"] == L.of_story["b"] == L.of_story["c"]
    assert len({L.of_story[k] for k in "arz"}) == 3
    assert all(r["relation"] == "RELATED_EVENT" for r in L.relations()) and len(L.relations()) >= 2


def test_no_serving_module_imports_the_rule_baseline():
    """The rule grouping left the serving path: only offline replay, training and evaluation may import it."""
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[1] / "src" / "trade_risk_api"
    offline = {"replay.py"}
    users = [p.relative_to(root).as_posix() for p in root.rglob("*.py")
             if re.search(r"baselines(\.| import )rules_v2|from trade_risk_api\.baselines import", p.read_text())
             and p.name not in offline and "baselines" not in p.parts]
    assert users == []
