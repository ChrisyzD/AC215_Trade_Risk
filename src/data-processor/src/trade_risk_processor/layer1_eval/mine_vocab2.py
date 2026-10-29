"""Vocabulary rules, round 3: mine_vocab's rules plus the event kinds of week 20261012 they did not cover
(experiments/layer1/MINE_RULES.md, "Second mining week").

Each addition names a kind of event, not the week's event: accidents at freight links (tunnels, rail lines, ports,
bridges), transport strikes and their end, commodity price moves, weak catch or output, halted goods flows,
cross-border energy sales, borders opened or closed, rules tightened or eased, attacks named by an energy ministry or
company. They were written from 20261012's 13 relevant coarse-miss titles that no mine_vocab rule found; on 20261005
they add no relevant title, so their benefit is measured on the week they were written from and is in-sample.
Like mine_vocab_x it keeps mine_vocab.base() of coarse (restructured 2026-10-28; same English pass set).
"""

import re

import pandas as pd

from trade_risk_processor.layer1_eval import mine_rules, mine_vocab

DERIVED_FROM = mine_vocab.DERIVED_FROM
COLUMNS = mine_vocab.COLUMNS

ADDITIONS = {
    'link_accident': '\\b(?:tunnels?|rail lines?|freight trains?|railways?|ports?|bridges?)\\b.*\\b(?:crash\\w*|collid\\w+|collision|derail\\w+|casualt\\w+|hurt|injur\\w+)\\b|\\b(?:crash\\w*|collid\\w+|collision|derail\\w+|casualt\\w+|hurt|injur\\w+)\\b.*\\b(?:tunnels?|rail lines?|freight trains?|railways?|ports?|bridges?)\\b',
    'transport_strike': "\\b(?:rail|railway|train|port|dock|freight|truck(?:ing|er)?s?|customs|border|airport|cargo|transit|metro|bus|ferry|shipping|postal|pilots?') (?:workers?'? )?(?:strikes?|walk-?outs?|stoppages?)\\b|\\bstrikes? (?:\\w+ ){0,2}(?:over|ends?|ended|called off|suspended)\\b",
    'commodity_price': '\\b(?:oil|crude|brent|lng|diesel|wheat|rice|corn|soy\\w*|coffee|cocoa|sugar|copper|nickel|aluminium|aluminum|steel|iron ore|lithium|memory|dram|nand|chips?|fertili[sz]ers?|urea|gas)\\b.*\\b(?:soar\\w*|surg\\w+|spik\\w+|jump\\w*|plung\\w+|slump\\w*|tumbl\\w+|rall(?:y|ies|ied)|falls?|fell|rises?|rose|climb\\w*|slid\\w*|sink\\w*|record (?:high|low)|(?:costs?|prices?) (?:rise|rises|soar\\w*|jump\\w*|surg\\w+|climb\\w*|spike\\w*))\\b|\\b(?:soar\\w*|surg\\w+|spik\\w+|jump\\w*|plung\\w+|slump\\w*|tumbl\\w+|rall(?:y|ies|ied)|falls?|fell|rises?|rose|climb\\w*|slid\\w*|sink\\w*|record (?:high|low)|(?:costs?|prices?) (?:rise|rises|soar\\w*|jump\\w*|surg\\w+|climb\\w*|spike\\w*))\\b.*\\b(?:oil|crude|brent|lng|diesel|wheat|rice|corn|soy\\w*|coffee|cocoa|sugar|copper|nickel|aluminium|aluminum|steel|iron ore|lithium|memory|dram|nand|chips?|fertili[sz]ers?|urea|gas)\\b',
    'output_weak': '\\b(?:catch(?:es)?|harvests?|crops?|yields?|output|production|supply|supplies|landings)\\b.*\\b(?:weak\\w*|poor|low|lower|short\\w*|down|declin\\w+|drop\\w*|slump\\w*|plung\\w+|fail\\w*)\\b|\\b(?:weak\\w*|poor|low|lower|short\\w*|down|declin\\w+|drop\\w*|slump\\w*|plung\\w+|fail\\w*)\\b.*\\b(?:catch(?:es)?|harvests?|crops?|yields?|output|production|supply|supplies|landings)\\b',
    'goods_flow': '\\b(?:goods|cargo|aid|food|fuel|supplies|shipments?) (?:deliver\\w+|shipments?|flows?|traffic|transit|entry|imports?|exports?|trucks?|convoys?|crossings?)\\b|\\b(?:deliver\\w+|shipments?|flows?|entry) of (?:goods|cargo|fuel|supplies)\\b',
    'energy_trade': '\\b(?:electricity|power|gas|energy|oil|lng|coal) (?:sales|purchases|trade|deals?|swap)\\b',
    'border_open_close': '\\bborders? (?:\\w+ ){0,3}(?:open|opens|opening|reopen\\w*|closed|closes|closure|shut|sealed)\\b|\\b(?:open|reopen|close|shut|seal)\\w* (?:the |its )?(?:\\w+ ){0,2}borders?\\b',
    'rules_tightened': '\\b(?:tighten\\w*|eas\\w+|relax\\w*|loosen\\w*|lift\\w*|scrap\\w*|extend\\w*) (?:\\w+ ){0,2}(?:rules|regulations|restrictions|controls|curbs|standards|requirements|limits|bans?) (?:on|for)\\b',
    'energy_actor_attack': '\\b(?:(?:energy|oil|petroleum) (?:minister|ministry|chief|company|giant|firm|major)|oil (?:giant|major|company|firm))\\b.*\\b(?:attack\\w*|strikes?|drones?|missiles?)\\b|\\b(?:attack\\w*|strikes?|drones?|missiles?)\\b.*\\b(?:(?:energy|oil|petroleum) (?:minister|ministry|chief|company|giant|firm|major)|oil (?:giant|major|company|firm))\\b',
}
RULES = {**mine_vocab.RULES, **ADDITIONS}
_ADDITIONS = {k: re.compile("(?i)" + v) for k, v in ADDITIONS.items()}


def positive(f: pd.DataFrame) -> pd.DataFrame:
    """One boolean column per rule: mine_vocab's and the additions."""
    t = mine_rules.text(f)
    add = pd.DataFrame({k: mine_rules._search(rx, t) for k, rx in _ADDITIONS.items()}, index=f.index)
    return pd.concat([mine_vocab.positive(f), add], axis=1)


def keep(f: pd.DataFrame, exclude: bool = True) -> pd.Series:
    """mine_vocab.base OR any rule, minus mine_rules' exclusions when exclude."""
    k = mine_vocab.base(f) | positive(f).any(axis=1)
    if exclude:
        k &= ~mine_rules.exclusions(f)
    return k.astype(bool)
