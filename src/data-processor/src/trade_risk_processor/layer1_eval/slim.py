"""Slim coarse: the current layer 1 with the parts the vocabulary rules make redundant taken out
(experiments/layer1/MINE_RULES.md, "Slimming coarse").

  THEMES     one table: every theme of rules.STRONG, WEAK and CQIAO_THEMES (24 themes), read from the Themes column
             for any language. The current rule reads STRONG | WEAK from Themes for English titles and CQIAO_THEMES
             from V2Themes; on the mining weeks the one table covers the same rows (+6 non-English a week).
  KEYWORDS   the keyword lists of coarse that find a relevant article of their own on 20261005, one that no other
             component and no vocabulary rule finds: LOOSE_KW (1 of the 82 coarse-hit relevant titles) and
             DISRUPTION_KW (5). EXTRA_KW (0 own finds, 66 own rows a week) is dropped.

keep(frame) = THEMES | KEYWORDS | the mine_vocab rules, minus mine_rules' exclusions. The component analysis used
the 20261005 coarse-hit labels; DISRUPTION_KW was written from 20260921 titles; mine_vocab lists 20261005 and
20261012. The slim rule reads neither V2Themes nor Locations. Its instrument rule is mine_vocab's as it was when slim_x
was evaluated (INSTRUMENT_TERMS on the title and URL words): LOOSE_KW and EXTRA_KW, merged into mine_vocab's list on
2026-10-28, are not in it, so slim_x still drops EXTRA_KW.
"""

import re

import pandas as pd

from trade_risk_processor.jev_lab.inputs import disruption_kw
from trade_risk_processor.layer1_eval import mine_rules, mine_vocab
from trade_risk_processor.layer1_eval.rules import CQIAO_THEMES, LOOSE_KW, STRONG, WEAK, has_theme

DERIVED_FROM = ("20260921", "20261005", "20261012")
COLUMNS = ("title", "english", "DocumentIdentifier", "Themes", "SourceCommonName")
THEMES = frozenset(STRONG | WEAK | CQIAO_THEMES)
_INSTRUMENTS = re.compile("(?i)" + mine_vocab.alt(mine_vocab.INSTRUMENT_TERMS))


def themes(f: pd.DataFrame) -> pd.Series:
    """Rows whose Themes hold any theme of the merged table."""
    return has_theme(f["Themes"], THEMES)


def keywords(f: pd.DataFrame, loose: bool = True, disrupt: bool = True) -> pd.Series:
    """LOOSE_KW on English titles and DISRUPTION_KW on title plus URL words, as coarse applies them."""
    t = f["title"].astype(object)
    k = pd.Series(False, index=f.index)
    if loose:
        k |= f["english"].astype(bool) & t.map(lambda s: bool(LOOSE_KW.search(s)))
    if disrupt:
        k |= pd.Series([disruption_kw(a, u) for a, u in zip(t, f["DocumentIdentifier"])], index=f.index)
    return k


def keep(f: pd.DataFrame, use_themes: bool = True, loose: bool = True, disrupt: bool = True,
         exclude: bool = True) -> pd.Series:
    """The merged theme table, the kept keyword lists and the vocabulary rules, minus the exclusions when exclude."""
    pairs = mine_vocab.positive(f, [n for n in mine_vocab.RULES if n != "instruments"]).any(axis=1)
    k = pairs | pd.Series(mine_rules._search(_INSTRUMENTS, mine_rules.text(f)), index=f.index) | keywords(f, loose, disrupt)
    if use_themes:
        k |= themes(f)
    if exclude:
        k &= ~mine_rules.exclusions(f)
    return k.astype(bool)
