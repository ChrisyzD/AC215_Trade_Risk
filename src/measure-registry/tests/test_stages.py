"""Stage rules on real USTR titles."""

import pytest

from trade_risk_registry import stages

CHINA = ": China's Acts, Policies, and Practices Related to Technology Transfer, Intellectual Property, and Innovation"


@pytest.mark.parametrize("title, expected", [
    ("Notice of Determination and Request for Public Comment Concerning Proposed Determination of Action "
     "Pursuant to Section 301" + CHINA, {"determination", "proposed"}),
    ("Notice of Action and Request for Public Comment Concerning Proposed Determination of Action Pursuant to "
     "Section 301" + CHINA, {"final", "proposed"}),
    ("Notice of Action Pursuant to Section 301" + CHINA, {"final"}),
    ("Notice of Modification of Section 301 Action" + CHINA, {"modified"}),
    ("Request for Comments Concerning Proposed Modification of Action Pursuant to Section 301" + CHINA,
     {"proposed"}),
    ("Procedures To Consider Requests for Exclusion of Particular Products From the Determination of Action "
     "Pursuant to Section 301" + CHINA, {"exclusion"}),
    ("Request for Comments Concerning the Extension of Particular Exclusions Granted Under the $300 Billion Action "
     "Pursuant to Section 301" + CHINA, {"extended"}),
    ("Request for Comments on Additional Modifications to the 301 Action To Address COVID-19" + CHINA,
     {"exclusion"}),
    ("Initiation of Section 301 Investigation: Vietnam's Acts, Policies, and Practices Related to Currency "
     "Valuation", {"initiated"}),
    ("Notice of Public Hearing in Section 301 Investigation of Vietnam's Acts, Policies, and Practices Related to "
     "Currency Valuation", {"procedural"}),
    ("Notice of Determination Pursuant to Section 301: India's Digital Services Tax", {"determination"}),
    ("Proposed Action in Section 301 Investigation of India's Digital Services Tax", {"proposed"}),
    ("Termination of Action in the Section 301 Digital Services Tax Investigation of Turkey and Further Monitoring",
     {"terminated"}),
    ("Notice of Determination and Action Pursuant to Section 301: Enforcement of U.S. WTO Rights in Large Civil "
     "Aircraft Dispute", {"final"}),
    ("Section 301 Petition on Mexico's Acts, Policies, and Practices Concerning Seasonal and Perishable "
     "Agricultural Products", {"petition"}),
    ("Request for Comments in Four-Year Review of Actions Taken in the Section 301 Investigation" + CHINA,
     {"review"}),
    ("Something USTR never wrote", {"unclassified"}),
])
def test_classify(title, expected):
    assert {s for s, _ in stages.classify(title)} == expected


def test_every_fired_rule_is_named():
    fired = stages.classify("Notice of Action and Request for Public Comment Concerning Proposed Determination of "
                            "Action Pursuant to Section 301" + CHINA)
    assert sorted(r for _, r in fired) == ["final.title_notice_of_action", "proposed.title_proposed"]


def test_primary_and_conflicts():
    assert stages.primary_stage(["proposed", "final"]) == "final"
    assert stages.conflicts(["proposed", "final"]) == ["final+proposed"]
    assert stages.conflicts(["determination", "proposed"]) == []
