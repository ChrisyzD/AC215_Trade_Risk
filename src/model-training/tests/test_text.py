import json
from pathlib import Path

from trade_risk_training import text

CASES = json.loads((Path(__file__).parent / "fixtures" / "slug_cases.json").read_text())["cases"]


def test_slug_matches_jev_lab_on_real_urls():
    # the pairs were made by data-processor's jev_lab.inputs.slug, the URL words Jev was shown
    assert len(CASES) > 300
    for c in CASES:
        assert text.slug(c["url"]) == c["url_words"], c["url"]


def test_render_order_names_and_missing_fields():
    r = text.render("US raises tariffs", "reuters.com", "us raises tariffs", ["China", "United States", "China"],
                    ["WTO"])
    assert r == "US raises tariffs | reuters.com | us raises tariffs | China, United States | WTO"
    assert text.render("Title only") == "Title only |  |  |  | "
    assert text.render("t", locations="Paris") == "t |  |  | Paris | "
    many = [f"place {i}" for i in range(20)]
    assert text.render("t", locations=many).count(",") == text.MAX_NAMES - 1
