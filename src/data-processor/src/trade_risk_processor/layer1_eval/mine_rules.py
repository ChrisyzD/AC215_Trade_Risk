"""Layer-1 rules written from the mining week 20261005 (experiments/layer1/MINING_WEEKS.md), on top of the current
coarse rule (rules.coarse):

  POSITIVE   patterns on the title plus the URL words for what coarse misses: attacks on ships, airports and
             production or transport infrastructure, labour strikes, plants halting output, tightening supply, animal
             and crop disease, crossings closed, bans on goods, policy words the old keyword lists lack, critical
             minerals, emergency stock releases, flights halted, low rivers, logistics events
  THEMES     GKG V2Themes that mark the same events from the body text (MARITIME_INCIDENT first); a method says
             which it uses and how many mentions it needs
  EXCLUDE    patterns and sources of what coarse passes without ever being relevant: auto-generated stock notes
             (ticker in brackets, "Shares Bought by", the MarketBeat network), sports, lifestyle, junk titles

Every pattern was written from the 20261005 labels only: the 94 relevant titles coarse missed, the borderline and
none titles the screen passed, and the 1,500 labelled coarse-hit titles. No place, event or company name of that
week is used. On 20261005 the exclusions drop no relevant title, inside coarse or among the rows the positive rules
add (scratch lab: 20261005 coarse-hit 1,500 labels, coarse-miss 3,789). The tune weeks were not looked at.

A method combines them with keep(frame, themes=..., exclude=...). Methods built on them list DERIVED_FROM as the
union of coarse's weeks and 20261005, and name this module in SOURCES so its text is part of their fingerprint.
"""

import re

import numpy as np
import pandas as pd

from trade_risk_processor.jev_lab.inputs import slug
from trade_risk_processor.layer1_eval import rules

DERIVED_FROM = ("20261005",)
COLUMNS = (*rules.COMPONENT_COLUMNS, "SourceCommonName")

# Vocabulary shared by several rules (all case-insensitive; "(?i)" is added when compiling).
_SHIP = r"(?:ships?|seafarers?|sailors?|crews?|crew members?|mariners?|merchant (?:ships?|vessels?)|m[vt] [a-z]+|boats?|ferr(?:y|ies)|barges?)"
_HIT = (r"(?:attack\w*|hit|struck|strikes?|drones?|missiles?|hijack\w*|pira\w+|sank|sunk|sinks?|sinking|seiz\w+|detain\w+|"
        r"explo\w+|fire|collision|collid\w+|aground|capsiz\w+|damaged|boarded|intercept\w+|blockad\w+)")
_INFRA = (r"(?:oil|energy|gas|refiner\w*|plants?|facilit\w+|pipelines?|ports?|terminals?|power (?:plants?|stations?)|grid|rail\w*|"
          r"railways?|factor(?:y|ies)|depots?|hubs?|mills?|smelters?|mines?|infrastructure|locomotives?|bridges?|warehouses?|silos?|"
          r"storage|tank farms?)")
_ATTACK = r"(?:strikes?|attack\w*|drones?|missiles?|bomb\w*|shell\w*|hits?|struck|destroy\w*|blaze|fire|explosion|sabotag\w*)"
_PROD = (r"(?:plants?|factor(?:y|ies)|mills?|smelters?|refiner\w+|facilit\w+|production|output|operations|assembly|fabs?|"
         r"foundr(?:y|ies)|shipyards?|mines?)")
_HALT = (r"(?:shutting|shuts?|shutdown|closing|closes?|closure|mothball\w*|idl(?:e|es|ed|ing)|destroy\w*|fire|blaze|explosion|"
         r"halt\w*|suspend\w*|curtail\w*|cuts?|reduc\w+|headaches?|disrupt\w*|paus\w+|stopp\w+|evacuat\w+|outage)")
_LABOUR = r"(?:strikes?|industrial action|walk-?outs?|lockouts?|work stoppages?|striking|stoppage|go-slow|picket\w*)"
_WORKPLACE = (r"(?:unions?|workers?|employees|staff|plants?|factor(?:y|ies)|mines?|miners|ports?|terminals?|refiner\w+|mills?|docks?|"
              r"dockers|rail|railways?|freight|production|authori[sz]\w+|ballot|votes?|bargaining|wages?|pay|deadlock|escalat\w+|"
              r"truckers?|drivers?|pilots?|crews?)")
_SUPPLY = r"(?:supply|supplies|suppliers?|stocks?|reserves?|inventor(?:y|ies)|availability|stockpiles?)"
_TIGHT = (r"(?:tight\w*|shortfalls?|short|shortages?|cuts?|squeeze\w*|crunch|deplet\w*|dwindl\w*|low|release\w*|emergency|rebound\w*|"
          r"disrupt\w*|constrain\w*|reduc\w+|loses?|lost|crisis|scarc\w+|run(?:s|ning)? (?:low|out|dry)|exhaust\w+)")
_GOODS = (r"(?:imports?|exports?|goods|products?|sales?|chinese|foreign|russian|chemicals?|devices?|phones?|cars?|vehicles?|food|meat|"
          r"beef|poultry|fish|seafood|drones?|routers?|labs?|equipment|materials?|steel|plastics?|quartz|stone|pesticides?|additives?|"
          r"dyes?|toys?|items|shipments?|cargo|servers|chips?|minerals?|metals?|fuel|oil|gas|lng|coal|grain|wheat|rice|sugar|cotton|"
          r"textiles?|apparel|garments?|cosmetics|drugs|medicines?|vapes?|e-?cigarettes?|alcohol|wine|beer|spirits|tobacco|timber|wood|"
          r"paper|fertili[sz]ers?|tyres?|tires?|batteries|solar|panels?|evs?|electric vehicles?)")
_BAN = r"(?:ban(?:s|ned|ning)?|barred|prohibit\w*|outlaw\w*)"
_CROSSING = r"(?:checkpoints?|border (?:crossings?|posts?|points?|trade|gates?)|land ports?|crossings?|trade routes?|corridors?)"
_OPENCLOSE = r"(?:suspend\w*|clos\w+|shut|reopen\w*|halt\w*|block\w*|open\w*|disrupt\w*)"

POSITIVE = {
    "ship_attack": rf"\b{_SHIP}\b.*\b{_HIT}\b|\b{_HIT}\b.*\b{_SHIP}\b",
    "piracy": r"\b(?:hijack\w*|pirac?y|pirates?)\b",
    "sea_lane": r"\b(?:safe (?:\w+ ){0,3}passage|shipping lanes?|sea lanes?|chokepoints?|seaborne trade|sea routes?)\b",
    "airport_attack": (r"\bairports?\b.*\b(?:attack\w*|missiles?|drones?|strikes?|hit|struck|explo\w+|closed|closure|suspend\w*|"
                       r"evacuat\w*|shut)\b|\b(?:attack\w*|missiles?|drones?|strikes?|hit|struck|explo\w+)\b.*\bairports?\b"),
    "infra_attack": rf"\b{_ATTACK}\b.*\b{_INFRA}\b|\b{_INFRA}\b.*\b{_ATTACK}\b",
    "labour_strike": rf"\b{_LABOUR}\b.*\b{_WORKPLACE}\b|\b{_WORKPLACE}\b.*\b{_LABOUR}\b",
    "plant_halt": rf"\b{_PROD}\b.*\b{_HALT}\b|\b{_HALT}\b.*\b{_PROD}\b",
    "supply_tight": rf"\b{_SUPPLY}\b.*\b{_TIGHT}\b|\b{_TIGHT}\b.*\b{_SUPPLY}\b",
    "supply_phr": (r"\b(?:supply (?:cuts?|shock|squeeze|crunch|shortfall|disruption|gap|glut|surplus)|key (?:input|ingredient|component|"
                   r"supplier)|loses? (?:key|access to)|cut off|cutoff|(?:top|largest|biggest|key|main|leading|major) (?:supplier|"
                   r"exporter|importer|buyer|source|producer|shipper)|energy purchases|joint purchas\w+|(?:electricity|power|gas|oil|"
                   r"fuel|lng|lpg|coal|wheat|grain) (?:from|imports?|exports?|supply|supplies|shipments?|flows?|deliveries|cuts?)|"
                   r"(?:importing|exporting|imported|exported|importation|exportation|re-?exports?|shipments?)|harvests?|"
                   r"output (?:falls?|drops?|plunges?|cut|halted|slumps?))\b"),
    "agri_disease": (r"\b(?:foot[- ]and[- ]mouth|FMD|bird flu|avian (?:flu|influenza)|H5N\d|swine fever|ASF|bluetongue|lumpy skin|"
                     r"sea lice|citrus greening|disease[- ]free|locusts?|salmonella|listeria|e\. ?coli|mad cow|BSE|anthrax|"
                     r"newcastle disease|blight|fruit fly|quarantine|cull\w*)\b"),
    "crop_weather": (r"\b(?:acreage|paddy|yields?|sowing|plantings?|plantations?|orchards?|vineyards?|cattle|livestock|herds?|poultry|"
                     r"dairy|fisher\w+|catch|growers?|farmers?)\b.*\b(?:dips?|falls?|drops?|declin\w+|toll|hit|damag\w+|loss(?:es)?|"
                     r"short\w*|deficient|rains?|frost|heat|disease|cull\w*|lower|slump\w*|plunge\w*|destroy\w*|wip\w+ out|ruin\w*)\b"),
    "border_cross": rf"\b{_CROSSING}\b.*\b{_OPENCLOSE}\b|\b(?:suspend\w*|clos\w+|shut|reopen\w*|halt\w*|block\w*)\b.*\b{_CROSSING}\b",
    "ban_goods": rf"\b(?:{_BAN}|blocks?|blocked|halts?)\b.*\b{_GOODS}\b|\b{_GOODS}\b.*\b{_BAN}\b",
    "policy_words": (r"\b(?:countervailing|safeguard (?:duty|duties|measures?|tariffs?|investigation|probe)|anti-?subsidy|rules of origin|"
                     r"carbon border|cbam|entity list|blacklist\w*|trade remed\w+|non-?tariff|levy|levies|curbs?|certification|"
                     r"decertif\w+|forced labou?r|local[- ]content|halal|PFAS|PFHxA|preferential (?:price|rate|tariff|access|treatment)|"
                     r"market access|opens? (?:its |the |up )?markets?|protectionis\w+|subsid(?:y|ies|i[sz]ed?)|procurement|"
                     r"(?:export|import) (?:licen[cs]es?|permits?|licensing|rules?|regime|regulations?|requirements?|controls?|curbs?|"
                     r"duty|duties|tax(?:es)?|levy|levies|ban|bans|quota|quotas|restrictions?|halt|suspension|clearance|inspections?)|"
                     r"trade bloc|CPTPP|RCEP|USMCA|AfCFTA|mercosur|association agreement|excise|surcharge|price caps?|"
                     r"restricted (?:\w+ )?(?:goods|items|products|chips|technology|servers|equipment|exports?|imports?)|"
                     r"smuggl\w+ (?:\w+ )?(?:chips?|servers?|technology|goods|equipment|parts|components|fuel|oil|gold|minerals?)|"
                     r"(?:local|domestic) (?:vehicle|purchas\w+|sourcing|manufactur\w+|content)|directive on|"
                     r"mandatory (?:certification|labell?ing|standards?)|labell?ing (?:rules?|requirements?|law)|"
                     r"(?:import|export|trade|customs) (?:data|figures|volumes?|growth|fell|rose|jump\w*|plunge\w*|surge\w*|slump\w*)|"
                     r"trade (?:chief|minister|ministry|secretary|commissioner|representative|envoy|bloc|routes?|hub|corridors?|ties|"
                     r"relations|partners?|measures?|restrictions?|curbs?|truce|negotiat\w*|office|mission|flows?|volumes?|data|figures|"
                     r"embargo|law|act|bill|rules?|tensions?|spat|row|fight|friction|cooperation|pact|accord|framework|regime|zone|"
                     r"group|council|body|commission|concessions?)|(?:free|fair|cross-border|bilateral|global|world|international|"
                     r"foreign|two-way|maritime|regional) trade|trad(?:e|ing) (?:with|between))\b"),
    "crit_minerals": (r"\b(?:critical (?:raw )?(?:materials?|minerals?|metals?)|strategic (?:minerals?|metals?|projects?|raw materials?|"
                      r"stockpiles?)|tungsten|gallium|germanium|antimony|graphite|rare[- ]earths?|magnets?|uranium|cobalt|manganese|"
                      r"molybdenum|vanadium|iron ore|bauxite|alumina|dependence on (?:chinese|china|russia|foreign|imports?))\b"),
    "iea_reserves": r"\b(?:IEA|strategic (?:petroleum )?reserves?|SPR|stock release|emergency (?:stocks?|reserves?|release)|release of reserves)\b",
    "flights_halt": (r"\b(?:flights? (?:suspended|cancell?ed|disrupted|halted|grounded|diverted)|airspace (?:closed|closure|shut)|"
                     r"(?:suspends?|cancels?|halts?) (?:all )?flights)\b"),
    "quake_storm": (r"\b(?:tsunami|quakes?|earthquakes?|landfall|typhoon|cyclone|hurricane|volcan\w+|erupt\w+|landslides?|mudslides?)\b.*"
                    r"\b(?:ports?|canal|refiner\w+|plants?|factor(?:y|ies)|mines?|exports?|supply|shipping|terminals?|rail|roads?|highway|"
                    r"bridge|crops?|harvest|farms?|output|production|oil|gas|lng|coast)\b"),
    "river_low": (r"\b(?:rivers?|waterways?|danube|rhine|mississippi|yangtze|mekong|paran[aá])\b.*\b(?:low|lowest|levels?|shallow|dry|"
                  r"drought|barges?|navigation|draft)\b"),
    "logistics": (r"\b(?:derail\w+|congestion|backlogs?|freight rates?|container rates?|shipping rates?|charter rates?|"
                  r"port (?:closed|closure|strike|congestion|shutdown|reopen\w*)|customs (?:strike|delays?|backlog)|truckers?'? strike|"
                  r"(?:shut|shutting|shutdown|idl\w+|halt\w*) (?:\w+ ){0,4}for (?:two|three|four|six|\d+|several) (?:weeks?|months?))\b"),
}
_POSITIVE = {k: re.compile("(?i)" + v) for k, v in POSITIVE.items()}

THEMES = ("MARITIME_INCIDENT", "MARITIME", "WB_1804_AIRPORTS", "WB_2298_REFINERIES")

# Exclusions are matched on the title alone. The ticker pattern is case-sensitive: "(NYSE:ABC)" is the auto-generated
# stock note's format; "(ABC:NYSE)" of a news site is left alone.
EXCLUDE = {
    "ticker": (r"\((?:NYSE|NASDAQ|OTCMKTS|TSE|NYSEARCA|LON|ASX|TSX|CVE|BATS|NYSEAMERICAN|OTC|FRA|ETR|HKG|SGX|NSE|BSE|CSE|JSE|STO|EPA|"
               r"AMS|BIT|SWX|KRX|TYO|SHA|SHE|BOM|OTCQB|OTCQX|NYSEMKT|TSXV|LSE|NASDAQGS|NASDAQGM|NASDAQCM|TADAWUL|CPH|HEL|OSL|WSE|VIE|"
               r"BME|NZE|IDX|KLSE|SET|TPE|TWSE)\s*:\s*[A-Z0-9.\-]{1,8}\)"),
    "stock_note": (r"(?i)\b(?:shares? (?:bought|sold|purchased|acquired|held) by|short interest|price target|moving average|"
                   r"should you (?:buy|sell)|12-month (?:low|high)|52-week (?:low|high)|form 8\.3|earnings estimates|"
                   r"rating (?:lowered|raised|upgraded|downgraded|reiterated|cut|increased)|insider (?:buying|selling|sells|buys)|"
                   r"(?:buys|sells|acquires|purchases|trims|raises|lowers|reduces|increases|boosts|cuts) (?:[0-9,]+ shares|stake|"
                   r"position|holdings)|stake in|holdings in|consensus (?:rating|recommendation|target|estimate)|brokerages|"
                   r"research analysts|market cap|stock (?:jumps|falls|rises|drops|gaps|position|rating|price|soars|slides|surges|"
                   r"plunges|rallies|climbs|dips|tumbles|gains)|dividend|hedge funds?|analyst (?:upgrades?|downgrades?|ratings?)|"
                   r"outperform|underperform|strong[- ]buy|hold rating|buy rating|sell rating|eps|q[1-4] earnings|"
                   r"earnings (?:call|preview|beat|miss)|target price)\b"),
    "sports": (r"(?i)\b(?:NFL|NBA|MLB|NHL|WNBA|NCAA|MLS|quarterback|point guard|pitcher|draft picks?|roster|touchdowns?|playoffs?|"
               r"wide receiver|linebacker|free agency|trade (?:rumou?rs?|deadline|package|grades?|chips?|proposal)|traded to|hat-?trick|"
               r"premier league|champions league|la liga|bundesliga|serie a|cricket|test match|t20|ipl|rugby|golf|tennis|grand prix|"
               r"formula 1|f1|ufc|boxing|wrestling|nascar|super bowl|world series|stanley cup|olympic|fifa|uefa|"
               r"transfer (?:news|window|rumou?rs?|fee|saga)|loan move|midfielder|striker|goalkeeper|defender|rookie|head coach)\b"),
    "lifestyle": (r"(?i)\b(?:recipes?|cookies|cake|bake|baking|how to cook|teaspoons?|tablespoons?|horoscope|obituar\w+|crossword|"
                  r"wordle|puzzle|review:|hands-on|unboxing|movie|film|trailer|netflix|episode|season \d|box office|celebrity|actress|"
                  r"actor|singer|album|concert|tour dates|fashion|skincare|makeup|wedding|dating|astrology|lottery|powerball|jackpot|"
                  r"casino|betting odds|sportsbook)\b"),
    "junk_title": r"(?i)^(?:page \w+ \||tag:|terms (?:&|and) conditions|privacy policy|\| page|featured news|untitled|home$|news$|[\w.-]+\.(?:jpg|png|pdf)$)",
}
_EXCLUDE = {k: re.compile(v) for k, v in EXCLUDE.items()}
# Sources whose every article is an auto-generated stock note (the MarketBeat network).
EXCLUDE_SOURCES = frozenset({"themarketsdaily.com", "tickerreport.com", "dailypolitical.com", "etfdailynews.com",
                             "americanbankingnews.com", "marketbeat.com", "wkrb13.com", "zolmax.com", "thecerbatgem.com",
                             "modernreaders.com", "thelincolnianonline.com", "baseballnewssource.com", "com-unik.info",
                             "defenseworld.net"})


def _search(rx: re.Pattern, strings) -> np.ndarray:
    return np.fromiter((bool(rx.search(s)) for s in strings), bool, len(strings))


def text(f: pd.DataFrame) -> np.ndarray:
    """Title plus URL words, what the positive rules read."""
    return (f["title"].fillna("").astype(object) + " || " + f["DocumentIdentifier"].map(slug)).to_numpy(object)


def positive(f: pd.DataFrame) -> pd.DataFrame:
    """One boolean column per positive rule."""
    t = text(f)
    return pd.DataFrame({k: _search(rx, t) for k, rx in _POSITIVE.items()}, index=f.index)


def theme(f: pd.DataFrame, name: str, min_count: int = 1) -> pd.Series:
    """Rows whose V2Themes mention the theme at least min_count times."""
    rx = re.compile(rf"(?:^|;){re.escape(name)},")
    v = f["V2Themes"].fillna("").to_numpy(object)
    return pd.Series(np.fromiter((len(rx.findall(s)) >= min_count for s in v), bool, len(v)), index=f.index)


def exclusions(f: pd.DataFrame) -> pd.Series:
    """Rows an exclusion pattern or source matches."""
    t = f["title"].fillna("").astype(object).to_numpy(object)
    m = np.zeros(len(f), bool)
    for rx in _EXCLUDE.values():
        m |= _search(rx, t)
    m |= f["SourceCommonName"].isin(EXCLUDE_SOURCES).to_numpy()
    return pd.Series(m, index=f.index)


def keep(f: pd.DataFrame, themes: dict | None = None, exclude: bool = True) -> pd.Series:
    """coarse OR any positive rule OR any of the themes ({name: min_count}), minus the exclusions when exclude."""
    k = rules.coarse(f) | positive(f).any(axis=1)
    for name, n in (themes or {}).items():
        k |= theme(f, name, n)
    if exclude:
        k &= ~exclusions(f)
    return k.astype(bool)
