"""Vocabulary rules: five general word lists and the pair rules built from them, written from the mining weeks
(experiments/layer1/MINE_RULES.md, "Vocabulary rules").

  GOODS      commodities, products, industries
  ASSETS     logistics and production assets: ships, ports, airports, pipelines, plants, mines, farms ...
  GOV        government trade measures: ban, restrict, tariff, quota, licence, sanction, suspend, seize ...
  SHOCK      shocks to supply or transport: attack, strike, drone, blaze, shut, halt, shortage, flood, disease ...
  NATION     nationality adjectives (countries only; regions and bare abbreviations left out)
  plus LABOUR / LABOUR_ACTION (unions, workers x strike, walkout), RIVER / LEVELS, CASUALTY, and INSTRUMENTS, single
  terms that need no pair (countervailing, CBAM, export licence, trade bloc, IEA, disease-free, importing, ...)

A pair rule passes a title (plus its URL words) that holds a word from each of two lists, in either order. Each pair
takes the sub-list that fits it: goods pair only with shocks that are not road accidents or house fires, and words
that are goods in a trade title and something else elsewhere (cars, phones, drugs, gold, food, planes, weapons) are
left out altogether, because every pair they entered passed hundreds of crashes, seizures and sports titles for no
relevant one. No event, place, company or person name is used; nationalities are a list of their own.

Measured on 20261005 (labels) and 20261012; the per-rule numbers are in MINE_RULES.md. The exclusions are
mine_rules.EXCLUDE / EXCLUDE_SOURCES.

What the methods keep of the old coarse rule (restructured 2026-10-28, MINE_RULES.md "Restructuring mine_vocab_x"):
  THEMES       one table, the themes of rules.STRONG, WEAK and CQIAO_THEMES, read from Themes for any language
  base()       THEMES OR DISRUPTION_KW (title plus URL words)
  INSTRUMENTS  holds LOOSE_KW and EXTRA_KW term by term, matched on the title alone as coarse matched them
On the four frozen weeks before the test week this passes exactly the English titles coarse's parts passed, plus a
few non-English titles (coarse read STRONG, WEAK, LOOSE_KW and EXTRA_KW on English titles only).
"""

import re

import pandas as pd

from trade_risk_processor.jev_lab.inputs import disruption_kw, slug
from trade_risk_processor.layer1_eval import mine_rules
from trade_risk_processor.layer1_eval.rules import CQIAO_THEMES, STRONG, WEAK, has_theme

DERIVED_FROM = ("20261005", "20261012")
COLUMNS = ("title", "DocumentIdentifier", "Themes", "SourceCommonName")
THEMES = frozenset(STRONG | WEAK | CQIAO_THEMES)

GOODS = [
    r"oil", r"crude", (r"(?:natural |shale |piped |pipeline )?gas (?:supply|supplies|exports?|imports?|flows?|deliveries|prices?|shipments?|"
                      r"pipelines?|fields?|output|production|cuts?|cutoff|storage|reserves?|contracts?)"), r"lng", r"lpg", r"fuels?", r"diesel", r"petrol", r"gasoline",
    r"jet fuel", r"kerosene", r"coal", r"coke", r"electricity", r"uranium", r"naphtha", r"ethanol", r"biofuels?",
    r"wheat", r"rice", r"corn", r"maize", r"soy(?:a|beans?)?", r"grains?", r"cereals?", r"barley", r"sorghum", r"sugar", r"coffee", r"cocoa",
    r"palm oil", r"vegetable oil", r"sunflower oil", r"rapeseed", r"canola", r"cotton", r"rubber", r"beef", r"pork", r"poultry", r"chicken",
    r"dairy", r"milk", r"cheese", r"butter", r"seafood", r"shrimp", r"prawns?", r"salmon", r"tuna", r"bananas?", r"pineapples?", r"citrus",
    r"avocados?", r"tomato(?:es)?", r"onions?", r"potato(?:es)?", r"garlic", r"spices?", r"almonds?", r"cashews?", r"fertili[sz]ers?", r"urea",
    r"potash", r"phosphates?", r"pesticides?", r"livestock", r"cattle", r"hogs?", r"pigs?", r"sheep", r"lamb", r"mutton", r"timber", r"lumber",
    r"pulp", r"flowers?", r"wine", r"beer", r"spirits", r"whisk(?:e)?y", r"tobacco", r"cigarettes?", r"vapes?", r"flour", r"edible oil",
    r"foodstuffs?", r"meat", r"crops?", r"harvests?", r"paddy", r"acreage", r"yields?",
    r"steel", r"iron ore", r"aluminium", r"aluminum", r"copper", r"nickel", r"zinc", r"lithium", r"cobalt", r"rare[- ]earths?", r"tungsten",
    r"gallium", r"germanium", r"antimony", r"graphite", r"platinum", r"palladium", r"titanium", r"manganese", r"molybdenum", r"vanadium",
    r"chromium", r"bauxite", r"alumina", r"scrap", r"cement", r"minerals?", r"metals?", r"ores?", r"critical (?:raw )?materials?",
    r"chips?", r"semiconductors?", r"dram", r"nand", r"wafers?", r"electronics", r"smartphones?", r"laptops?", r"servers?", r"gpus?",
    r"processors?", r"routers?", r"batter(?:y|ies)", r"evs?", r"electric vehicles?", r"autos?", r"automobiles?", r"auto parts", r"tyres?",
    r"tires?", r"aircraft", r"machinery", r"equipment", r"turbines?", r"solar (?:panels?|modules?|cells?)", r"pharmaceuticals?", r"medicines?",
    r"vaccines?", r"insulin", r"antibiotics?", r"medical devices?", r"chemicals?", r"plastics?", r"polymers?", r"pvc", r"resins?", r"textiles?",
    r"apparel", r"garments?", r"clothing", r"footwear", r"toys?", r"furniture", r"cosmetics?", r"appliances?", r"consumer goods",
    r"merchandise", r"commodit(?:y|ies)", r"quartz", r"(?:engineered|artificial|manufactured) stone", r"imports?", r"exports?", r"cargo(?:es)?",
    r"shipments?", r"raw materials?",
]
ASSETS = [
    r"ships?", r"vessels?", r"tankers?", r"freighters?", r"bulk carriers?", r"bulkers?", r"container ships?", r"cargo ships?",
    r"merchant ships?", r"ferr(?:y|ies)", r"barges?", r"seafarers?", r"sailors?", r"crew members?", r"mariners?", r"ports?", r"seaports?",
    r"harbou?rs?", r"terminals?", r"docks?", r"wharf", r"wharves", r"berths?", r"canals?", r"straits?", r"shipping lanes?", r"sea lanes?",
    r"waterways?", r"airports?", r"airspace", r"air cargo", r"rail freight", r"railways?", r"railroads?", r"freight trains?", r"locomotives?",
    r"trucking", r"truckers?", r"border crossings?", r"checkpoints?", r"customs posts?", r"pipelines?", r"refiner(?:y|ies)", r"plants?",
    r"factor(?:y|ies)", r"mills?", r"smelters?", r"foundr(?:y|ies)", r"fabs?", r"shipyards?", r"mines?", r"oil ?fields?", r"gas ?fields?",
    r"depots?", r"warehouses?", r"silos?", r"power (?:plants?|stations?)", r"substations?", r"lng terminals?", r"production lines?",
    r"assembly lines?", r"supply chains?", r"logistics", r"infrastructure", r"farms?", r"plantations?", r"orchards?", r"greenhouses?",
    r"cold storage", r"ports of entry", r"energy (?:facilit\w+|infrastructure|sites?|installations?)",
    r"oil (?:facilit\w+|sites?|installations?|hubs?|depots?|plants?)", r"(?:oil|energy|logistics|export|shipping|transport|freight|port) hubs?",
]
GOV = [
    r"ban(?:s|ned|ning)?", r"barred", r"blocks?", r"blocked", r"prohibit\w*", r"outlaw\w*", r"restrict\w*", r"curb\w*", r"capped",
    r"quotas?", r"tariffs?", r"dut(?:y|ies)", r"lev(?:y|ies)", r"surcharges?", r"impos\w+", r"slap\w+", r"sanction\w*", r"embargo(?:es)?",
    r"export controls?", r"licen[cs]\w+", r"permits?", r"certif\w+", r"decertif\w+", r"suspend\w*", r"suspension", r"halt\w*", r"freez\w+",
    r"frozen", r"seiz\w+", r"confiscat\w+", r"anti-?dumping", r"countervailing", r"safeguards?", r"subsid\w+", r"rebates?", r"waiv\w+",
    r"exempt\w*", r"phase[- ]?outs?", r"mandat\w+", r"labell?ing", r"clearance", r"customs", r"procurement", r"local[- ]content",
    r"boycott\w*", r"blacklist\w*", r"entity list", r"cut ?off", r"rationing", r"price caps?", r"minimum price", r"stockpil\w+",
    r"reserves? release", r"dumping", r"retaliat\w+", r"trade (?:truce|dispute|deal|talks|war|pact|agreement|measures?)", r"disease[- ]free",
]
SHOCK = [
    r"attack\w*", r"strikes?", r"struck", r"drones?", r"missiles?", r"rockets?", r"bomb\w*", r"shell\w*", r"explo\w+", r"blasts?", r"blaze",
    r"sabotag\w+", r"hijack\w*", r"pirac?y", r"pirates?", r"sank", r"sunk", r"sinks?", r"sinking", r"capsiz\w+", r"collision", r"collid\w+",
    r"aground", r"boarded", r"hit", r"damag\w+", r"destroy\w*", r"wreck\w*", r"shut", r"shuts", r"shutdown", r"shut down", r"shutting",
    r"closures?", r"closed", r"closes?", r"closing", r"halt\w*", r"suspend\w*", r"stopp\w+", r"idl(?:e|es|ed|ing)", r"mothball\w*",
    r"curtail\w*", r"(?:output|production|supply) cuts?", r"cuts? (?:output|production|supply|shipments?|exports?|deliveries)", r"reduc\w+",
    r"outages?", r"blackouts?", r"disrupt\w*", r"shortages?", r"shortfalls?", r"short of", r"squeeze\w*", r"crunch", r"tight\w*", r"deplet\w*",
    r"dwindl\w*", r"scarc\w+", r"rationing", r"backlogs?", r"congestion", r"stranded", r"blockad\w+", r"walk-?outs?", r"lockouts?",
    r"industrial action", r"stoppages?", r"picket\w*", r"floods?", r"flooding", r"hurricanes?", r"typhoons?", r"cyclones?", r"storms?",
    r"quakes?", r"earthquakes?", r"tsunamis?", r"droughts?", r"frost", r"heat ?waves?", r"wildfires?", r"bushfires?", r"landslides?",
    r"mudslides?", r"erupt\w+", r"volcan\w+", r"disease", r"outbreaks?", r"flu", r"fever", r"virus", r"contaminat\w+", r"spills?", r"leaks?",
    r"derail\w+", r"evacuat\w+", r"collapse\w*", r"glut", r"surplus", r"deficient", r"rains?", r"monsoon", r"toll", r"foot[- ]and[- ]mouth",
    r"fmd", r"bird flu", r"avian (?:flu|influenza)", r"h5n\d", r"swine fever", r"asf", r"bluetongue", r"lumpy skin", r"sea lice",
    r"citrus greening", r"locusts?", r"salmonella", r"listeria", r"e\. ?coli", r"mad cow", r"bse", r"anthrax", r"newcastle disease", r"blight",
    r"fruit fly", r"quarantine", r"cull\w*", r"fires?", r"accidents?", r"low (?:water )?levels?", r"critically low",
]
# Goods pair with the shocks that are not road accidents or house fires ("vehicle fire", "car crash" are not supply news).
SHOCK_FOR_GOODS = [w for w in SHOCK if w not in (r"fires?", r"accidents?", r"collapse\w*", r"evacuat\w+")]
LABOUR = [r"unions?", r"workers?", r"employees", r"staff", r"bargaining", r"ballots?", r"strike (?:authori[sz]ation|votes?|action|ballot)",
          r"authori[sz]\w+ (?:a |to )?strike", r"wages?", r"pay dispute", r"dockworkers?", r"longshore\w*", r"truckers?", r"drivers?", r"pilots?",
          r"crews?", r"miners?", r"steelworkers?", r"autoworkers?", r"jobs?", r"job cuts?", r"layoffs?"]
LABOUR_ACTION = [r"strikes?", r"striking", r"walk-?outs?", r"lockouts?", r"industrial action", r"stoppages?", r"picket\w*", r"deadlock",
                 r"go-slow", r"escalat\w+", r"strike over"]
NATION = [
    r"chinese", r"russian", r"american", r"european", r"eu", r"british", r"german", r"french", r"italian", r"spanish", r"dutch", r"belgian",
    r"swiss", r"austrian", r"polish", r"czech", r"hungarian", r"romanian", r"bulgarian", r"greek", r"turkish", r"ukrainian", r"belarusian",
    r"serbian", r"norwegian", r"swedish", r"danish", r"finnish", r"estonian", r"latvian", r"lithuanian", r"portuguese", r"irish", r"indian",
    r"pakistani", r"bangladeshi", r"sri lankan", r"nepali", r"japanese", r"korean", r"taiwanese", r"vietnamese", r"thai", r"indonesian",
    r"malaysian", r"singaporean", r"filipino", r"philippine", r"cambodian", r"burmese", r"mongolian", r"kazakh", r"uzbek", r"australian",
    r"new zealand", r"canadian", r"mexican", r"brazilian", r"argentin(?:e|ian)", r"chilean", r"peruvian", r"colombian", r"venezuelan",
    r"ecuadorian", r"bolivian", r"paraguayan", r"uruguayan", r"cuban", r"saudi", r"emirati", r"qatari", r"kuwaiti", r"bahraini", r"omani",
    r"iranian", r"iraqi", r"israeli", r"egyptian", r"jordanian", r"lebanese", r"syrian", r"yemeni", r"afghan", r"nigerian", r"ghanaian",
    r"kenyan", r"ethiopian", r"tanzanian", r"ugandan", r"south african", r"zambian", r"zimbabwean", r"namibian", r"mozambican", r"angolan",
    r"congolese", r"senegalese", r"ivorian", r"moroccan", r"algerian", r"tunisian", r"libyan", r"sudanese", r"foreign", r"overseas",
]
RIVER = [r"rivers?", r"waterways?", r"danube", r"rhine", r"mississippi", r"yangtze", r"mekong", r"paran[aá]"]
LEVELS = [r"low", r"lowest", r"levels?", r"shallow", r"dry", r"drought", r"barges?", r"navigation", r"draft"]
CASUALTY = [r"injur\w+", r"wounded", r"killed"]
# Instrument terms written from the mining weeks; they read the title and the URL words.
INSTRUMENT_TERMS = [
    r"countervailing", r"safeguard (?:duty|duties|measures?|tariffs?|investigation|probe)", r"anti-?dumping", r"anti-?subsidy", r"rules of origin",
    r"carbon border", r"cbam", r"entity list", r"trade remed\w+", r"non-?tariff", r"lev(?:y|ies)", r"curbs?", r"certification", r"decertif\w+",
    r"forced labou?r", r"local[- ]content", r"halal", r"pfas", r"pfhxa", r"preferential (?:price|rate|tariff|access|treatment)", r"market access",
    r"opens? (?:its |the |up )?markets?", r"protectionis\w+", r"subsid(?:y|ies|i[sz]ed?)",
    (r"(?:export|import) (?:licen[cs]es?|permits?|licensing|rules?|regime|regulations?|requirements?|controls?|curbs?|duty|duties|tax(?:es)?|"
     r"levy|levies|bans?|quotas?|restrictions?|halt|suspension|clearance|inspections?)"), r"trade bloc", r"cptpp", r"rcep", r"usmca", r"afcfta",
    r"mercosur", r"association agreement", r"surcharge", r"price caps?",
    r"restricted (?:\w+ )?(?:goods|items|products|chips|technology|servers|equipment|exports?|imports?)",
    r"smuggl\w+ (?:\w+ )?(?:chips?|servers?|technology|equipment|parts|components|fuel|oil|minerals?)",
    r"(?:local|domestic) (?:vehicle|purchas\w+|sourcing|manufactur\w+|content)", r"mandatory (?:certification|labell?ing|standards?)",
    r"labell?ing (?:rules?|requirements?|law)", r"(?:import|export|trade|customs) (?:data|figures|volumes?|growth|fell|rose|jump\w*|plunge\w*|surge\w*|slump\w*)",
    (r"trade (?:chief|minister|ministry|secretary|commissioner|representative|envoy|bloc|routes?|hub|corridors?|ties|relations|partners?|measures?|"
     r"restrictions?|curbs?|truce|negotiat\w*|office|mission|flows?|volumes?|data|figures|embargo|law|act|bill|rules?|tensions?|spat|row|fight|"
     r"friction|cooperation|pact|accord|framework|regime|zone|group|council|body|commission|concessions?)"),
    r"(?:free|fair|cross-border|bilateral|global|world|international|foreign|two-way|maritime|regional) trade", r"trad(?:e|ing) (?:with|between)",
    r"critical (?:raw )?(?:materials?|minerals?|metals?)", r"strategic (?:minerals?|metals?|projects?|raw materials?|stockpiles?)",
    r"dependence on (?:chinese|china|russia|foreign|imports?)", r"iea", r"strategic (?:petroleum )?reserves?", r"spr", r"stock release",
    r"emergency (?:stocks?|reserves?|release)", r"release of reserves", r"disease[- ]free", r"harvests?",
    r"key (?:input|ingredient|component|supplier)", r"loses? (?:key|access to)",
    r"(?:top|largest|biggest|key|main|leading|major) (?:supplier|exporter|importer|buyer|source|producer|shipper)", r"energy purchases",
    r"joint purchas\w+", r"(?:electricity|power|gas|oil|fuel|lng|lpg|coal|wheat|grain) (?:from|imports?|exports?|supply|supplies|shipments?|flows?|deliveries|cuts?)",
    r"importing", r"exporting", r"imported", r"exported", r"importation", r"exportation", r"re-?exports?", r"shipments?",
    r"output (?:falls?|drops?|plunges?|cut|halted|slumps?)", r"flights? (?:suspended|cancell?ed|disrupted|halted|grounded|diverted)",
    r"airspace (?:closed|closure|shut)", r"safe (?:\w+ ){0,3}passage", r"shipping lanes?", r"sea lanes?", r"chokepoints?",
    r"supply (?:cuts?|shock|squeeze|crunch|shortfall|disruption|gap|glut|surplus|reduction|cutback)", r"cut ?off", r"reduction in (?:\w+ )?supply",
    r"(?:shut|shutting|shutdown|idl\w+|halt\w*) (?:\w+ ){0,4}for (?:two|three|four|six|\d+|several) (?:weeks?|months?)",
]
# rules.LOOSE_KW and EXTRA_KW term by term ("(?i)" + alt(terms) is each pattern exactly; a test checks it). They read
# the title only, as coarse read them: on the URL words they would pass 39-53 more English titles a week.
LOOSE_TERMS = [r"tariffs?", r"exports?", r"imports?", r"exporters?", r"importers?", r"customs", r"dut(?:y|ies)", r"quotas?",
               r"dumping", r"sanctions?", r"embargo", r"wto", r"ustr",
               r"trade (?:deal|war|talks|pact|agreement|deficit|surplus|barriers?|polic(?:y|ies)|dispute)"]
EXTRA_TERMS = [r"(?:oil|diesel|gas|lng|energy|fuel|grain|steel|chip|mineral)s? deals?", r"waivers?", r"embargo(?:es)?",
               r"section (?:122|201|232|301)", r"de minimis", r"export controls?", r"rare earths?",
               r"trade (?:truce|negotiat\w+|envoy|representative)"]
INSTRUMENTS = [*INSTRUMENT_TERMS, *LOOSE_TERMS, *EXTRA_TERMS]
VOCAB = {"GOODS": GOODS, "ASSETS": ASSETS, "GOV": GOV, "SHOCK": SHOCK, "NATION": NATION, "LABOUR": LABOUR, "LABOUR_ACTION": LABOUR_ACTION,
         "RIVER": RIVER, "LEVELS": LEVELS, "CASUALTY": CASUALTY, "INSTRUMENTS": INSTRUMENTS}


def alt(words) -> str:
    return r"\b(?:" + "|".join(words) + r")\b"


def pair(a, b) -> str:
    """A word of each list, in either order."""
    return f"{alt(a)}.*{alt(b)}|{alt(b)}.*{alt(a)}"


RULES = {
    "goods_x_gov": pair(GOODS, GOV),
    "goods_x_shock": pair(GOODS, SHOCK_FOR_GOODS),
    "assets_x_shock": pair(ASSETS, SHOCK),
    "assets_x_gov": pair(ASSETS, GOV),
    "assets_x_casualty": pair(ASSETS, CASUALTY),
    "nation_x_goods": pair(NATION, GOODS),
    "nation_x_gov": pair(NATION, GOV),
    "labour_x_action": pair(LABOUR, LABOUR_ACTION),
    "river_x_levels": pair(RIVER, LEVELS),
    "instruments": alt(INSTRUMENTS),
}
_RULES = {k: re.compile("(?i)" + v) for k, v in RULES.items()}
# "instruments" reads the whole list on the title and INSTRUMENT_TERMS on the URL words.
_URL_INSTRUMENTS = re.compile("(?i)" + alt(INSTRUMENT_TERMS))
# The pairs that found no relevant title of their own on 20261005 (every title they found, another rule found too).
NO_OWN_FIND = ("assets_x_gov", "nation_x_goods", "nation_x_gov")


def positive(f: pd.DataFrame, names=None) -> pd.DataFrame:
    """One boolean column per rule (all rules, or the names given)."""
    t = mine_rules.text(f)
    out = {}
    for k, rx in _RULES.items():
        if names is not None and k not in names:
            continue
        if k == "instruments":
            title = f["title"].fillna("").astype(object).to_numpy(object)
            url = f["DocumentIdentifier"].map(slug).to_numpy(object)
            out[k] = mine_rules._search(rx, title) | mine_rules._search(_URL_INSTRUMENTS, url)
        else:
            out[k] = mine_rules._search(rx, t)
    return pd.DataFrame(out, index=f.index)


def base(f: pd.DataFrame) -> pd.Series:
    """What the methods keep of coarse besides the instrument terms: the theme table and DISRUPTION_KW."""
    url_kw = [disruption_kw(a, u) for a, u in zip(f["title"].astype(object), f["DocumentIdentifier"])]
    return has_theme(f["Themes"], THEMES).astype(bool) | pd.Series(url_kw, index=f.index, dtype=bool)


def keep(f: pd.DataFrame, names=None, exclude: bool = True) -> pd.Series:
    """base OR any of the rules, minus mine_rules' exclusions when exclude."""
    k = base(f) | positive(f, names).any(axis=1)
    if exclude:
        k &= ~mine_rules.exclusions(f)
    return k.astype(bool)
