import json
from datetime import date

from trade_risk_baseline import report, trace


def alert_json(alert_id="a1", run=1, prob=0.4, stage="proposal", **over):
    return dict(
        alert_id=alert_id, as_of="2026-10-18", horizon_end="2026-12-13", run_index=run,
        query_id="us_tariff", implementer="US", affected_markets=["US"],
        instrument_group="import_barrier", direction="restrictive", stage=stage,
        product_text="steel", hs_codes=["72"], product_scope="specific", severity="high",
        measure_summary="tariff on steel", expected_effective_date=None,
        prob_in_force_within_8w=prob, probability_rationale="announced",
        already_in_force_at_issue=False,
        citations=[{"gkg_record_id": "20261010090000-7", "url": "https://x/a", "source": "x",
                    "available_at": "2026-10-10T09:00:00+00:00", "text_source": "gkg_card"}],
        model="gemini-3.8-flash", model_version="v1", prompt_version="v1",
        embed_model="bge", generated_at="2026-10-18T00:00:00+00:00",
    ) | over


def write_runs(runs: dict[int, list[dict]]):
    d = report.alerts_dir("2026-10-18")
    d.mkdir(parents=True, exist_ok=True)
    for i, alerts in runs.items():
        (d / f"run{i}.json").write_text(json.dumps(alerts), encoding="utf-8")


def test_stability_counts_agreement_across_runs(isolated_dirs):
    write_runs({
        1: [alert_json("a1", 1, 0.4), alert_json("a2", 1, 0.7)],
        2: [alert_json("a1", 2, 0.5)],
        3: [alert_json("a1", 3, 0.6)],
    })
    md = report.stability("2026-10-18")
    assert "3/3" in md   # a1 in every run
    assert "1/3" in md   # a2 in one
    assert "Distinct alert ids: 2" in md


def test_stability_reports_probability_spread(isolated_dirs):
    write_runs({1: [alert_json("a1", 1, 0.2)], 2: [alert_json("a1", 2, 0.8)]})
    md = report.stability("2026-10-18")
    assert "0.50" in md          # mean
    assert "0.424" in md         # stdev of {0.2, 0.8}


def test_stability_flags_field_level_disagreement(isolated_dirs):
    write_runs({
        1: [alert_json("a1", 1, stage="proposal")],
        2: [alert_json("a1", 2, stage="passed")],
    })
    assert "passed/proposal" in report.stability("2026-10-18")


def test_stability_without_alerts_does_not_crash(isolated_dirs):
    assert "No alert files found" in report.stability("2026-10-18")


def test_spotcheck_renders_alerts_with_their_prompt_excerpt(isolated_dirs):
    write_runs({1: [alert_json("a1", 1)]})
    trace.append({
        "call_id": "c", "retrieved": [],
        # The first document is glued to the DOCUMENTS header by a single newline, and the
        # body carries its own blank lines -- both broke the old blank-line splitter.
        "prompt": "DOCUMENTS\n[20261010090000-7] Steel tariff headline\n"
                  "  source: x | visible: 2026-10-10\n"
                  "  Body text that actually went into the prompt.\n\nSecond paragraph.",
    }, "2026-10-18")

    md = report.spotcheck("2026-10-18", n=5)
    assert "tariff on steel" in md
    assert "https://x/a" in md
    assert "Body text that actually went into the prompt." in md
    assert md.count("- [ ]") == 3
    assert "not an evaluation" in md


def test_spotcheck_sampling_is_deterministic(isolated_dirs):
    write_runs({1: [alert_json(f"a{i}", 1) for i in range(20)]})
    assert report.spotcheck("2026-10-18", n=5, seed=7) == report.spotcheck("2026-10-18", n=5, seed=7)


def test_spotcheck_handles_an_empty_run(isolated_dirs):
    write_runs({1: []})
    assert "no alerts" in report.spotcheck("2026-10-18").lower()


def test_prompt_blocks_parses_the_first_document_after_the_header():
    """The first document has only a single newline before it, not a blank line."""
    prompt = ("preamble\n\nDOCUMENTS\n"
              "[20261010090000-1] First\n  source: a\n  body one\n\n"
              "[20261011090000-2] Second\n  source: b\n  body two")
    blocks = report._prompt_blocks(prompt)
    assert set(blocks) == {"20261010090000-1", "20261011090000-2"}
    assert blocks["20261010090000-1"].startswith("[20261010090000-1] First")
    assert "body one" in blocks["20261010090000-1"]
    assert "DOCUMENTS" not in blocks["20261010090000-1"]


def test_prompt_blocks_keeps_a_body_containing_blank_lines():
    prompt = ("DOCUMENTS\n[20261010090000-1] First\n  source: a\n  para one\n\npara two\n\n"
              "[20261011090000-2] Second\n  source: b\n  body two")
    blocks = report._prompt_blocks(prompt)
    assert "para two" in blocks["20261010090000-1"]
    assert "body two" not in blocks["20261010090000-1"]
