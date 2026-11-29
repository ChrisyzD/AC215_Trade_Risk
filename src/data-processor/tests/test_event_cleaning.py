"""Cleanup of extracted text and quality flags (event_data.cleaning): what each rule drops, what must be kept (dates,
figures, quotes, policy details, short list items), recoverability and determinism. No dependencies."""

from trade_risk_processor.event_data import cleaning, config

HEADLINE = "Country A raises steel tariffs to 50 percent"
BODY = [
    ("Country A raised tariffs on imported steel to 50 percent on Tuesday, the trade ministry said in a statement "
     "published on 14 Oct 2026, citing a surge in shipments from three countries."),
    ("Officials said the measure would apply to hot-rolled coil and plate. Industry groups, which sign up members "
     "through a weekly newsletter, warned that buyers would face higher costs within weeks."),
    "\"We will not subscribe to a race to the bottom,\" the minister told reporters at 10:30 GMT.",
    "Tariff rate: 50%",
    "Affected countries",
    "- Country B",
    "- Country C",
    "The duties take effect on November 1, 2026, and will be reviewed after 180 days.",
]


def clean(raw: str, headline: str = HEADLINE, page_title: str | None = None) -> dict:
    return cleaning.clean(raw, headline, page_title, config.CLEAN)


def rules(c: dict, lines: list[str]) -> dict:
    return {lines[r["line"]]: r["rule"] for r in c["removed"]}


def test_rules_drop_boilerplate_and_keep_article_lines():
    boiler = {
        HEADLINE: "title_line",
        "https://news.example.com/2026/10/14/steel-tariffs": "url_line",
        "14 Oct 2026, 17:45 GMT+10": "timestamp_line",
        "2026-10-13T09:56+0000": "timestamp_line",
        "press@example.com": "contact_line",
        "Get the latest headlines straight to your inbox. Sign up to our free email newsletter here.":
            "subscription_prompt",
        "Subscribe to The Daily Prime and read the ePaper online.": "subscription_prompt",
        "Discover the latest Business News, Sensex, and Nifty updates on Example News.": "site_promo",
        "Business News›World›Country A raises steel tariffs": "navigation",
        "Read the original article on Example Insider": "navigation",
        "Advertisement": "navigation",
        "RELATED: Country B files WTO complaint over steel duties": "related_link",
        "By Jane Doe for Example.com": "byline",
        "Jane Doe is a senior trade reporter with fifteen years of experience covering commodities.":
            "author_profile",
        "Copyright © 2026 Example News. All Rights Reserved.": "legal_footer",
    }
    lines = [HEADLINE, "https://news.example.com/2026/10/14/steel-tariffs", "14 Oct 2026, 17:45 GMT+10",
             "Business News›World›Country A raises steel tariffs", BODY[0], "Advertisement", BODY[1], BODY[2],
             "RELATED: Country B files WTO complaint over steel duties", BODY[3], BODY[4], BODY[5], BODY[6], BODY[7],
             "2026-10-13T09:56+0000", "press@example.com",
             "Get the latest headlines straight to your inbox. Sign up to our free email newsletter here.",
             "Subscribe to The Daily Prime and read the ePaper online.",
             "Discover the latest Business News, Sensex, and Nifty updates on Example News.",
             "Read the original article on Example Insider", "By Jane Doe for Example.com",
             "Jane Doe is a senior trade reporter with fifteen years of experience covering commodities.",
             "Copyright © 2026 Example News. All Rights Reserved."]
    c = clean("\n".join(lines))
    assert rules(c, lines) == boiler
    assert c["text"].split("\n") == BODY                     # every article line kept, unchanged and in order


def test_teasers_metadata_blocks_and_keyword_lines():
    teasers = ["KYIV, Ukraine: Russian strikes across Ukraine killed several people overnight, as Kyiv accused...",
               "PARIS, France: A major cyberattack on supermarket refrigeration systems in France caused..."]
    meta = ["2026-10-13T09:56+0000", "world", "dmitry peskov", "russia", "Example International",
            "feedback@example.com", "en_EN"]
    tags = "dmitry peskov, donald trump, russia, moscow, european union (eu)"
    lines = BODY[:2] + teasers + meta + [tags, BODY[7]]
    c = clean("\n".join(lines))
    r = rules(c, lines)
    assert all(r[t] == "teaser_list" for t in teasers) and r[tags] == "keyword_line"
    assert {r[m] for m in meta} == {"timestamp_line", "contact_line", "metadata_block"}
    assert c["text"].split("\n") == BODY[:2] + [BODY[7]]

    # Without URL, contact or timestamp lines around them, short lines are kept (headings, list items, names)
    labels = ["Affected countries", "- Country B", "- Country C", "Economic cooperation", "Bilateral relations",
              "Next steps", "Country B", "Country C"]
    assert clean("\n".join(BODY[:2] + labels))["removed"] == []
    # One teaser-like line alone is kept: an article paragraph may end with an ellipsis
    assert clean("\n".join(BODY[:2] + ["The minister paused and said: we will see…"]))["removed"] == []


def test_dates_figures_and_long_lines_are_not_dropped():
    keep = ["300,000", "Q3 2026 results", "On 14 Oct 2026 the ministry raised the rate to 50%.",
            ("Subscribe to the view that tariffs are taxes, the senator told a committee hearing on Tuesday about the "
             "proposed relief fund for manufacturers in the state, and you will see the costs."),  # prompt-like start
            ("Sign up for the program closes on November 1, the agency said, after which no exemptions will be granted "
             "to importers under the new rules announced last week by the commerce ministry and customs.")]
    assert clean("\n".join(BODY[:2] + keep))["removed"] == []
    # Prompts and disclaimers inside long paragraphs are kept: wording rules only apply to short lines
    long_promo = "Subscribe to " + " ".join(["the trade bulletin"] * 20)
    assert clean("\n".join(BODY[:2] + [long_promo]))["removed"] == []


def test_repeated_passages_keep_one_copy_and_restore():
    summary = BODY[0] + BODY[1] + " " + BODY[7]          # a page's summary: paragraphs glued without separators
    lines = [HEADLINE, BODY[0], summary, BODY[0], BODY[1], BODY[7], BODY[7]]
    c = clean("\n".join(lines))
    assert [(r["line"], r["rule"]) for r in c["removed"]] == [(0, "title_line"), (1, "repeated_passage"),
                                                            (2, "repeated_passage"), (5, "repeated_passage")]
    assert c["text"].split("\n") == [BODY[0], BODY[1], BODY[7]]
    kept = set(c["text"].lower().split())
    for r in c["removed"][1:]:                            # nothing of a dropped copy is missing from the text
        assert cleaning.coverage(lines[r["line"]], cleaning._shingles(c["text"].replace("\n", " "), 5), 5) >= 0.9
        assert len(set(lines[r["line"]].lower().split()) - kept) <= 3
    raw = "\n".join(lines)
    assert cleaning.restore(raw, c["removed"]) == c["text"] and clean(raw) == c          # recoverable, deterministic
    assert clean("") == {"text": None, "removed": []}


def test_about_the_author_block_and_title_variants():
    lines = ["About the Author", "\"Normal is an illusion.\"", "— Agent009 (View Profile)",
             "Views : 3,254 | Category: Misc News", BODY[0] + " " + BODY[1], "Read Article"]
    c = clean("\n".join(lines))
    assert [r["rule"] for r in c["removed"]] == ["navigation", "author_profile", "author_profile", "author_profile",
                                                "navigation"]
    # The page title matches too; a lead sentence that only starts like the headline is kept
    page_title = "Steel tariffs of 50 percent announced by Country A - Example News"
    lead = "Country A raises steel tariffs to 50 percent from Tuesday after a surge in imports"
    c = clean("\n".join(["Steel tariffs of 50 percent announced by Country A", lead, BODY[1]]), page_title=page_title)
    assert [r["rule"] for r in c["removed"]] == ["title_line"] and c["text"].split("\n")[0] == lead


def test_quality_flags():
    q = config.QUALITY

    def flags(lines, html=None, status="ok"):
        raw = "\n".join(lines)
        return cleaning.quality(raw, clean(raw), html, status, q)

    def words(n, i=0):                                    # distinct paragraphs (identical ones would be collapsed)
        return " ".join(f"w{i}x{j}" for j in range(n))

    full = flags([words(100, i) for i in range(4)])
    assert not (full["short_text"] or full["partial_text"] or full["boilerplate_suspected"])
    brief = flags([words(100)])
    assert brief["short_text"] and not brief["partial_text"] and brief["quality_notes"] == ["short:100"]
    assert flags([words(100)], status="too_short")["short_text"] is False
    teaser = flags([words(120), "Subscribe to The Example Times Prime to continue reading."])
    assert teaser["partial_text"] and "paywall_phrase" in teaser["quality_notes"]
    excerpt = flags([words(140), "Read Article"])
    assert excerpt["partial_text"] and "excerpt_link" in excerpt["quality_notes"]
    markup = b'<script>{"isAccessibleForFree": "https://schema.org/False"}</script>'
    assert flags([words(120)], markup)["partial_text"]                      # paywall markup on a short text
    assert not flags([words(200, 1), words(200, 2)], markup)["partial_text"]  # metered sites: full text despite it
    tail = flags([words(200), "Jane Doe is a staff reporter covering agriculture for Example TV.", words(30, 1),
                  words(25, 2)])
    assert tail["boilerplate_suspected"] and "lines_after_author_bio:2" in tail["quality_notes"]
    left = flags([words(200), "Share this story with your cookies settings"])
    assert left["boilerplate_suspected"] and left["residual_markers"] == ["cookies", "share"]
    assert cleaning.quality(None, None, None, "no_text", q)["quality_notes"] is None
