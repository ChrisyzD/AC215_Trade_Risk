"""HS codes for people and for matching: chapter names, sectors, and a keyword lookup.

The keyword table is deliberately small. It serves the rule-based profile parser and derives
codes for events whose source gave none (every baseline alert so far). The main system's
classification layer will replace the event side of this.
"""

import re

# HS-2 chapter names (short).
CHAPTERS: dict[str, str] = {
    "01": "Live animals", "02": "Meat", "03": "Fish and seafood", "04": "Dairy, eggs, honey",
    "05": "Other animal products", "06": "Plants and flowers", "07": "Vegetables", "08": "Fruit and nuts",
    "09": "Coffee, tea, spices", "10": "Cereals", "11": "Milling products", "12": "Oil seeds",
    "13": "Gums and resins", "14": "Plaiting materials", "15": "Fats and oils", "16": "Prepared meat and fish",
    "17": "Sugars", "18": "Cocoa", "19": "Cereal preparations", "20": "Prepared vegetables and fruit",
    "21": "Misc. food preparations", "22": "Beverages and spirits", "23": "Food residues, animal feed",
    "24": "Tobacco", "25": "Salt, stone, cement", "26": "Ores", "27": "Mineral fuels and oils",
    "28": "Inorganic chemicals", "29": "Organic chemicals", "30": "Pharmaceuticals", "31": "Fertilisers",
    "32": "Dyes, paints, inks", "33": "Cosmetics and perfumes", "34": "Soaps and waxes", "35": "Proteins, glues",
    "36": "Explosives", "37": "Photographic goods", "38": "Misc. chemicals", "39": "Plastics",
    "40": "Rubber", "41": "Hides and leather", "42": "Leather goods and bags", "43": "Furskins",
    "44": "Wood", "45": "Cork", "46": "Basketware", "47": "Pulp", "48": "Paper", "49": "Printed matter",
    "50": "Silk", "51": "Wool", "52": "Cotton", "53": "Other plant fibres", "54": "Man-made filaments",
    "55": "Man-made staple fibres", "56": "Wadding, cordage", "57": "Carpets", "58": "Special fabrics",
    "59": "Coated fabrics", "60": "Knitted fabrics", "61": "Apparel, knitted", "62": "Apparel, not knitted",
    "63": "Other textile articles", "64": "Footwear", "65": "Headgear", "66": "Umbrellas", "67": "Feathers",
    "68": "Stone and cement articles", "69": "Ceramics", "70": "Glass and glassware", "71": "Jewellery, precious metals",
    "72": "Iron and steel", "73": "Iron or steel articles", "74": "Copper", "75": "Nickel", "76": "Aluminium",
    "78": "Lead", "79": "Zinc", "80": "Tin", "81": "Other base metals", "82": "Tools and cutlery",
    "83": "Misc. base metal articles", "84": "Machinery", "85": "Electrical equipment", "86": "Railway equipment",
    "87": "Vehicles and parts", "88": "Aircraft", "89": "Ships", "90": "Optical and medical instruments",
    "91": "Clocks and watches", "92": "Musical instruments", "93": "Arms", "94": "Furniture and lighting",
    "95": "Toys and sports goods", "96": "Misc. manufactured articles", "97": "Works of art",
}

# HS-4 labels the table below uses.
HEADINGS: dict[str, str] = {
    "0201": "Beef, fresh or chilled", "0404": "Whey", "0701": "Potatoes", "0901": "Coffee",
    "1006": "Rice", "1201": "Soybeans", "1701": "Cane or beet sugar", "2203": "Beer", "2204": "Wine",
    "2208": "Spirits", "2523": "Cement", "2504": "Natural graphite", "2716": "Electrical energy",
    "2804": "Hydrogen and other gases", "2823": "Titanium oxides", "2836": "Carbonates (incl. lithium)",
    "2846": "Rare-earth compounds", "2904": "Nitrated hydrocarbons", "3208": "Paints and varnishes",
    "3904": "PVC and vinyl polymers", "3903": "Styrene polymers (incl. ABS)", "4011": "Tyres",
    "4202": "Handbags, luggage and cases", "4412": "Plywood", "6403": "Footwear, leather uppers",
    "6404": "Footwear, textile uppers", "7013": "Glassware for table and kitchen", "7208": "Flat-rolled steel",
    "7318": "Screws, bolts and fasteners", "7610": "Aluminium structures (windows, doors)",
    "8105": "Cobalt", "8411": "Turbines", "8507": "Batteries", "8517": "Phones", "8541": "Solar cells",
    "8542": "Integrated circuits", "8703": "Cars", "8708": "Vehicle parts", "8711": "Motorcycles",
    "9018": "Medical instruments", "9401": "Seats and sofas", "9403": "Other furniture", "9503": "Toys",
}

# Sector by HS-2 chapter range; HS-4 overrides below win.
_SECTOR_RANGES: list[tuple[int, int, str]] = [
    (1, 24, "agri_food"), (25, 25, "other"), (26, 26, "critical_minerals"), (27, 27, "energy_fuel"),
    (28, 29, "chemicals_plastics"), (30, 30, "pharma_medical"), (31, 40, "chemicals_plastics"),
    (41, 43, "textiles_apparel"), (44, 46, "wood_furniture"), (47, 49, "other"),
    (50, 67, "textiles_apparel"), (68, 71, "other"), (72, 83, "metals"), (84, 84, "machinery"),
    (85, 85, "electronics_semis"), (86, 89, "vehicles_parts"), (90, 90, "electronics_semis"),
    (91, 93, "other"), (94, 94, "wood_furniture"), (95, 96, "toys_consumer_goods"), (97, 97, "other"),
]
_SECTOR_OVERRIDES: dict[str, str] = {
    "2846": "critical_minerals", "2836": "critical_minerals", "2504": "critical_minerals",
    "8105": "critical_minerals", "2716": "energy_fuel", "2804": "energy_fuel",
    "7013": "toys_consumer_goods", "9018": "pharma_medical", "8541": "electronics_semis",
}

# keyword (regex on lowercased text, word-bounded) -> HS codes. Longer phrases first.
KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    (r"aluminium (?:windows?|doors?)|aluminum (?:windows?|doors?)|window and door", ("7610",)),
    (r"titanium dioxide|rutile", ("2823",)),
    (r"polyvinyl chloride|pvc", ("3904",)),
    (r"p-nitrotoluene|nitrotoluene", ("2904",)),
    (r"rare[- ]earths?", ("2846",)),
    (r"leather (?:footwear|shoes|boots)", ("6403",)),
    (r"sneakers|trainers|canvas shoes", ("6404",)),
    (r"footwear|shoes|boots", ("64",)),
    (r"handbags?|luggage|suitcases?|leather goods", ("4202",)),
    (r"upholstered|sofas?|couch(?:es)?|seating", ("9401",)),
    (r"furniture", ("94",)),
    (r"plywood", ("4412",)),
    (r"wood|timber|lumber|forestry|plantation", ("44",)),
    (r"glassware|drinking glasses", ("7013",)),
    (r"glass", ("70",)),
    (r"ceramics?|porcelain|tiles", ("69",)),
    (r"jewell?ery", ("71",)),
    (r"electric vehicles?|evs?|hybrid electric vehicles?|cars|passenger vehicles", ("8703",)),
    (r"motorcycles?", ("8711",)),
    (r"auto parts|vehicle parts|car parts", ("8708",)),
    (r"motor vehicles?|vehicles|automobiles|automotive", ("87",)),
    (r"tyres?|tires", ("4011",)),
    (r"semiconductors?|microchips?|chips", ("8542",)),
    (r"solar (?:cells?|panels?|modules?)", ("8541",)),
    (r"batteries|battery", ("8507",)),
    (r"smartphones?|mobile phones?", ("8517",)),
    (r"electrical equipment|electronics?|electronic goods", ("85",)),
    (r"machinery|machines|engineering goods|industrial equipment", ("84",)),
    (r"turbines?", ("8411",)),
    (r"medical (?:devices?|instruments?)", ("9018",)),
    (r"pharmaceuticals?|medicines?|drugs", ("30",)),
    (r"steel|iron", ("72",)),
    (r"fasteners|screws|bolts|hardware", ("7318",)),
    (r"aluminium|aluminum", ("76",)),
    (r"copper", ("74",)),
    (r"nickel", ("75",)),
    (r"cobalt", ("8105",)),
    (r"lithium", ("2836",)),
    (r"graphite", ("2504",)),
    (r"cement", ("2523",)),
    (r"fertili[sz]ers?", ("31",)),
    (r"hydrogen", ("2804",)),
    (r"electricity", ("2716",)),
    (r"crude|oil|diesel|petroleum|gasoline|lng|natural gas|fuels?", ("27",)),
    (r"abs plastic|abs", ("3903",)),
    (r"plastics?|polymers?|resins?", ("39",)),
    (r"paints?|coatings|varnish", ("3208",)),
    (r"chemicals?|dyes", ("29",)),
    (r"apparel|clothing|garments?", ("61", "62")),
    (r"textiles?|fabrics?", ("52", "54")),
    (r"leather", ("41",)),
    (r"toys?|games", ("9503",)),
    (r"whey", ("0404",)),
    (r"dairy|milk|cheese", ("04",)),
    (r"beef", ("0201",)),
    (r"meat|pork|poultry", ("02",)),
    (r"seafood|fish|shrimp", ("03",)),
    (r"potato(?:es)?", ("0701",)),
    (r"coffee", ("0901",)),
    (r"rice", ("1006",)),
    (r"soybeans?|soy", ("1201",)),
    (r"wheat|grain|cereals?", ("10",)),
    (r"molasses|sugar", ("1701",)),
    (r"beer", ("2203",)),
    (r"wine", ("2204",)),
    (r"spirits|whisky|whiskey|vodka|alcohol|alcoholic beverages", ("22",)),
    (r"fruit", ("08",)),
    (r"vegetables", ("07",)),
    (r"agricultural products|agri-food|food products|foodstuffs", ("02", "04", "07", "08", "10")),
]
_COMPILED = [(re.compile(rf"(?<![\w-])(?:{pat})(?![\w-])"), codes) for pat, codes in KEYWORDS]
_HS_MENTION = re.compile(
    r"\bhs(?:[- ]?(?:codes?|headings?))?\s*:?\s*((?:\d{4}(?:\s*(?:,|/|and|&)\s*)?)+)", re.I
)


def label(code: str) -> str:
    if code in HEADINGS:
        return HEADINGS[code]
    chapter = CHAPTERS.get(code[:2], "")
    return chapter if len(code) == 2 else (f"{chapter} ({code})" if chapter else code)


def sector_of(code: str) -> str:
    if code[:4] in _SECTOR_OVERRIDES:
        return _SECTOR_OVERRIDES[code[:4]]
    ch = int(code[:2])
    for lo, hi, sector in _SECTOR_RANGES:
        if lo <= ch <= hi:
            return sector
    return "other"


def most_specific(codes: list[str]) -> list[str]:
    """Drop a code when a longer code in the list starts with it (keep 7610 over 76)."""
    uniq = list(dict.fromkeys(codes))
    return [c for c in uniq if not any(o != c and o.startswith(c) for o in uniq)]


def codes_for_text(text: str) -> list[str]:
    """HS codes mentioned by keyword in free text, most specific first-seen order."""
    low = text.lower()
    found: list[str] = []
    spans: list[tuple[int, int]] = []
    for rx, codes in _COMPILED:
        for m in rx.finditer(low):
            # A phrase already claimed by a longer keyword ("aluminium windows") is not re-read
            # as its parts ("aluminium").
            if any(s <= m.start() and m.end() <= e for s, e in spans):
                continue
            spans.append((m.start(), m.end()))
            found.extend(codes)
    return most_specific(found)


def explicit_codes(text: str) -> list[str]:
    """Codes the user wrote after "HS" ("HS 9403, 7610"). Bare numbers are ignored: they are years."""
    out: list[str] = []
    for m in _HS_MENTION.finditer(text):
        out.extend(re.findall(r"\d{4}", m.group(1)))
    return [c for c in dict.fromkeys(out) if c[:2] in CHAPTERS]


def sectors_for_codes(codes: list[str]) -> list[str]:
    return list(dict.fromkeys(sector_of(c) for c in codes))


def overlap(a: list[str], b: list[str]) -> list[tuple[str, str]]:
    """Pairs of codes where one is a prefix of the other (72 matches 7208, and back)."""
    return [(x, y) for x in a for y in b if x.startswith(y) or y.startswith(x)]
