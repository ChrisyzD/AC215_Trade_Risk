"""Country names as the official documents write them -> ISO 3166-1 alpha-2 codes (EU for the European Union)."""

from __future__ import annotations

import re

NAMES: dict[str, list[str]] = {
    "AE": ["United Arab Emirates", "UAE"], "AF": ["Afghanistan"], "AL": ["Albania"], "AM": ["Armenia"],
    "AO": ["Angola"], "AR": ["Argentina", "Argentine"], "AT": ["Austria"], "AU": ["Australia", "Australian"],
    "AZ": ["Azerbaijan"], "BA": ["Bosnia and Herzegovina"], "BD": ["Bangladesh"], "BE": ["Belgium"],
    "BG": ["Bulgaria"], "BH": ["Bahrain"], "BN": ["Brunei"], "BO": ["Bolivia"], "BR": ["Brazil", "Brazilian"],
    "BS": ["Bahamas"], "BW": ["Botswana"], "BY": ["Belarus"], "BZ": ["Belize"], "CA": ["Canada", "Canadian"],
    "CH": ["Switzerland", "Swiss"], "CI": ["Cote d'Ivoire", "Côte d'Ivoire", "Ivory Coast"], "CL": ["Chile"],
    "CM": ["Cameroon"], "CN": ["People's Republic of China", "China", "Chinese", "PRC"], "CO": ["Colombia"],
    "CR": ["Costa Rica"], "CU": ["Cuba"], "CY": ["Cyprus"], "CZ": ["Czech Republic", "Czechia"],
    "DE": ["Germany", "German"], "DK": ["Denmark"], "DO": ["Dominican Republic"], "DZ": ["Algeria"],
    "EC": ["Ecuador"], "EE": ["Estonia"], "EG": ["Egypt"], "ES": ["Spain"], "ET": ["Ethiopia"],
    "EU": ["European Union"], "FI": ["Finland"], "FJ": ["Fiji"], "FR": ["France", "French Republic"],
    "GA": ["Gabon"], "GB": ["United Kingdom", "Great Britain", "Britain"], "GE": ["Georgia"], "GH": ["Ghana"],
    "GR": ["Greece"], "GT": ["Guatemala"], "GY": ["Guyana"], "HK": ["Hong Kong"], "HN": ["Honduras"],
    "HR": ["Croatia"], "HU": ["Hungary"], "ID": ["Indonesia"], "IE": ["Ireland"], "IL": ["Israel"],
    "IN": ["India", "Indian"], "IQ": ["Iraq"], "IR": ["Iran"], "IS": ["Iceland"], "IT": ["Italy"],
    "JM": ["Jamaica"], "JO": ["Jordan"], "JP": ["Japan", "Japanese"], "KE": ["Kenya"], "KG": ["Kyrgyzstan"],
    "KH": ["Cambodia"], "KP": ["Democratic People's Republic of Korea", "North Korea"],
    "KR": ["Republic of Korea", "South Korea", "Korea"], "KW": ["Kuwait"], "KZ": ["Kazakhstan"],
    "LA": ["Lao People's Democratic Republic", "Laos"], "LB": ["Lebanon"], "LK": ["Sri Lanka"], "LS": ["Lesotho"],
    "LT": ["Lithuania"], "LU": ["Luxembourg"], "LV": ["Latvia"], "LY": ["Libya"], "MA": ["Morocco"],
    "MD": ["Moldova"], "ME": ["Montenegro"], "MG": ["Madagascar"], "MK": ["North Macedonia"], "MM": ["Burma", "Myanmar"],
    "MN": ["Mongolia"], "MO": ["Macau", "Macao"], "MT": ["Malta"], "MU": ["Mauritius"], "MW": ["Malawi"],
    "MX": ["Mexico", "Mexican"], "MY": ["Malaysia"], "MZ": ["Mozambique"], "NA": ["Namibia"], "NG": ["Nigeria"],
    "NI": ["Nicaragua"], "NL": ["Netherlands"], "NO": ["Norway"], "NP": ["Nepal"], "NZ": ["New Zealand"],
    "OM": ["Oman"], "PA": ["Panama"], "PE": ["Peru"], "PG": ["Papua New Guinea"], "PH": ["Philippines"],
    "PK": ["Pakistan"], "PL": ["Poland"], "PT": ["Portugal"], "PY": ["Paraguay"], "QA": ["Qatar"],
    "RO": ["Romania"], "RS": ["Serbia"], "RU": ["Russian Federation", "Russia", "Russian"], "RW": ["Rwanda"],
    "SA": ["Saudi Arabia"], "SE": ["Sweden"], "SG": ["Singapore"], "SI": ["Slovenia"],
    "SK": ["Slovakia", "Slovak Republic"], "SN": ["Senegal"], "SV": ["El Salvador"], "SY": ["Syria"],
    "TH": ["Thailand", "Kingdom of Thailand"], "TJ": ["Tajikistan"], "TM": ["Turkmenistan"], "TN": ["Tunisia"],
    # "T[uuml]rkiye": the Federal Register's plain text spells a letter it cannot print by its name in brackets
    "TR": ["Türkiye", "Turkiye", "T[uuml]rkiye", "Turkey"], "TT": ["Trinidad and Tobago"], "TW": ["Taiwan"],
    "TZ": ["Tanzania"],
    "UA": ["Ukraine"], "UG": ["Uganda"], "UY": ["Uruguay"], "UZ": ["Uzbekistan"],
    "VE": ["Venezuela", "Venezuelan"], "VN": ["Socialist Republic of Vietnam", "Vietnam", "Viet Nam"],
    "YE": ["Yemen"], "ZA": ["South Africa"], "ZM": ["Zambia"], "ZW": ["Zimbabwe"],
}

_BY_NAME = {n.lower(): code for code, names in NAMES.items() for n in names}
# Longest first, so "Republic of Korea" wins over "Korea" and "Papua New Guinea" over nothing shorter
_RX = re.compile(r"(?<![\w])(" + "|".join(re.escape(n) for n in sorted(_BY_NAME, key=len, reverse=True)) + r")(?![\w])",
                 re.I)
_CASE_SENSITIVE = {"prc", "uae"}   # only as capitals: "prc" and "uae" are not words, but keep them exact

# Commerce case numbers start with a country code (A-570-xxx is China). The table holds the common ones; the build
# learns the rest from notices that name one country and carry one case number.
COMMERCE = {
    "122": "CA", "201": "MX", "274": "TT", "301": "CO", "307": "VE", "331": "EC", "337": "CL", "351": "BR", "357": "AR",
    "401": "SE", "403": "NO", "405": "FI", "412": "GB", "421": "NL", "423": "BE", "427": "FR", "428": "DE",
    "433": "AT", "437": "HU", "455": "PL", "469": "ES", "475": "IT", "485": "RO", "489": "TR", "507": "IR",
    "508": "IL", "518": "QA", "520": "AE", "533": "IN", "535": "PK", "538": "BD", "549": "TH", "552": "VN", "553": "LA",
    "555": "KH", "557": "MY", "559": "SG", "560": "ID", "565": "PH", "570": "CN", "580": "KR", "583": "TW",
    "588": "JP", "602": "AU", "614": "NZ", "791": "ZA", "801": "RS", "821": "RU", "822": "BY", "823": "UA",
    "833": "GE", "834": "KZ", "851": "CZ",
}


def countries_in(text: str | None) -> list[str]:
    """ISO codes of the countries named in `text`, in order of first mention, each once."""
    out: list[str] = []
    for m in _RX.finditer((text or "").replace("’", "'")):
        name = m.group(1)
        if name.lower() in _CASE_SENSITIVE and not name.isupper():
            continue
        code = _BY_NAME[name.lower()]
        if code not in out:
            out.append(code)
    return out


_SHORT = {"CN": "China", "KR": "South Korea", "KP": "North Korea", "VN": "Vietnam", "LA": "Laos", "RU": "Russia",
          "TR": "Türkiye", "CZ": "Czech Republic", "TH": "Thailand", "FR": "France"}


def name_of(code: str) -> str:
    """The name to show: 'China', not 'People's Republic of China'."""
    return _SHORT.get(code) or NAMES.get(code, [code])[0]
