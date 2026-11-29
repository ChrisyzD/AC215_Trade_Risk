"""Plain language in, structured fields out: profile descriptions and explorer searches.

Gemini (structured output, the same ``google-genai`` call as rag-baseline) through Vertex AI or an
API key (see ``config.gemini_backend``); otherwise, or when the call fails, a small rule-based parser.
The response always says which one ran (``parse_method`` / ``method``), so the UI can show it and nothing depends on the network.
"""

import json
import logging
import os
import re

from trade_risk_api import config, hs, spend
from trade_risk_api.models import (
    EventFilter,
    HSCodeLabel,
    LLMProfile,
    ProfileDraft,
)
from trade_risk_api.store import fill_codes, tokens
from trade_risk_api.vocab import COUNTRY_NAMES, LABELS, normalise_country, values, Sector

log = logging.getLogger(__name__)

US_STATES = (
    "alabama alaska arizona arkansas california colorado connecticut delaware florida georgia hawaii "
    "idaho illinois indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan "
    "minnesota mississippi missouri montana nebraska nevada ohio oklahoma oregon pennsylvania "
    "tennessee texas utah vermont virginia washington wisconsin wyoming"
).split() + ["new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota",
             "rhode island", "south carolina", "south dakota", "west virginia"]

_NAMES = sorted(COUNTRY_NAMES, key=len, reverse=True)
_COUNTRY_RX = re.compile(r"(?<![\w.])(" + "|".join(re.escape(n) for n in _NAMES) + r")(?![\w])", re.I)
_US_RX = re.compile(r"(?<![\w.])(US|U\.S\.A?\.?)(?![\w])")  # case-sensitive: "us" is a pronoun
_STATE_RX = re.compile(r"\b(" + "|".join(US_STATES) + r")\b", re.I)

_IMPORT_RX = re.compile(
    r"\b(import(?:s|er|ers|ing|ed)?|buy(?:s|ing)?|bought|sourc(?:e|es|ed|ing)|suppliers?|"
    r"comes? from|made in|manufactured in|purchas(?:e|es|ing))\b", re.I)
_EXPORT_RX = re.compile(
    r"\b(export(?:s|er|ers|ing|ed)?|sell(?:s|ing)? (?:abroad|overseas|internationally)|"
    r"customers? (?:abroad|overseas))\b", re.I)
_HOME_BEFORE = re.compile(
    r"\b(?:into|based in|located in|headquartered in|stores? in|staff in|offices? in|"
    r"warehouses? in|operate in|sell(?:s|ing)? (?:to|in|into)(?: the)?)\s+$", re.I)
_HOME_AFTER = re.compile(
    r"^\s+(?:\w+\s+){0,2}?(?:company|importer|exporter|manufacturer|maker|firm|business|"
    r"retailer|distributor|brand|wholesaler|retailers|stores|customers|shops|buyers)\b", re.I)


def _country_mentions(text: str) -> list[tuple[int, int, str]]:
    out = [(m.start(), m.end(), COUNTRY_NAMES[m.group(1).lower()]) for m in _COUNTRY_RX.finditer(text)]
    out += [(m.start(), m.end(), "US") for m in _US_RX.finditer(text)]
    return sorted(out)


# --- Profiles -----------------------------------------------------------------------------


def parse_profile_rules(text: str, method: str = "rules") -> ProfileDraft:
    notes: list[str] = []
    imp, exp = bool(_IMPORT_RX.search(text)), bool(_EXPORT_RX.search(text))
    role = "both" if imp and exp else "exporter" if exp else "importer"
    if not imp and not exp:
        notes.append("Role not stated, so we assumed importer.")

    mentions = _country_mentions(text)
    home = None
    for start, end, code in mentions:
        if code in config.MARKETS and (_HOME_BEFORE.search(text[:start]) or _HOME_AFTER.match(text[end:])):
            # "sell to Japan" makes Japan a customer market for an exporter, not home.
            if role == "exporter" and re.search(r"sell", text[max(0, start - 20):start], re.I):
                continue
            home = code
            break
    if home is None and _STATE_RX.search(text):
        home = "US"
    if home is None:
        home = "US"
        notes.append("Home market not stated, so we assumed the US.")

    partners: list[str] = []
    for _, _, code in mentions:
        c = normalise_country(code)
        if c != home and c not in partners:
            partners.append(c)
    if not partners:
        notes.append("No partner countries found. Add the countries you buy from or sell to.")

    codes = hs.most_specific(hs.explicit_codes(text) + hs.codes_for_text(text))[:8]
    if not codes:
        notes.append("No products recognised. Add HS-4 codes for what you trade.")
    elif any(len(c) == 2 for c in codes):
        notes.append("Some codes are broad HS chapters. Narrow them to HS-4 headings if you can.")

    draft = ProfileDraft(
        raw_text=text, parse_method=method, notes=notes, role=role, home_market=home,
        counterpart_countries=partners, hs_codes=[HSCodeLabel(code=c) for c in codes],
    )
    fill_codes(draft)
    return draft


PROFILE_PROMPT = """You turn a short business description into a structured trade profile for Trade Risk Weekly, \
an early-warning service on trade-policy measures for small and mid-sized importers.

Return:
- role: importer (buys goods from abroad), exporter (sells goods abroad), or both.
- home_market: where the business is based, the market it imports into or exports from. One of {markets}. \
EU member states count as EU. Null if the description does not say.
- counterpart_countries: the countries it buys from (importer) or sells to (exporter), as ISO 3166-1 alpha-2 \
codes. Use EU for EU member states. Do not include the home market.
- hs_codes: HS-4 headings (exactly 4 digits) for the goods it imports or exports. Only headings you are \
confident about, at most 8.
- sectors: the matching product sectors from the allowed list.
- notes: one short sentence for each thing you had to assume.

Description:
\"\"\"{text}\"\"\"
"""


def _ignore_missing_key_file() -> None:
    """Drop a GOOGLE_APPLICATION_CREDENTIALS that points at no file (e.g. the .env.example placeholder).

    google-auth would otherwise fail on it instead of falling through to gcloud ADC or the
    metadata server. We use no key files, so a missing path is always a leftover.
    """
    path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if path and not os.path.isfile(path):
        log.warning("GOOGLE_APPLICATION_CREDENTIALS=%s is not a file; ignoring it and using ADC", path)
        del os.environ["GOOGLE_APPLICATION_CREDENTIALS"]


def _client(backend: str | None = None):
    from google import genai
    from google.genai import types

    http = types.HttpOptions(timeout=int(config.GEMINI_TIMEOUT_S * 1000))
    backend = backend or config.gemini_backend()
    if backend == "vertex":
        _ignore_missing_key_file()
        return genai.Client(
            vertexai=True, project=config.GOOGLE_CLOUD_PROJECT, location=config.GOOGLE_CLOUD_LOCATION,
            http_options=http,
        )
    if backend == "api_key":
        # vertexai=False explicitly, so a stray GOOGLE_GENAI_USE_VERTEXAI can't redirect the key path.
        return genai.Client(vertexai=False, api_key=config.GEMINI_API_KEY, http_options=http)
    raise RuntimeError("Gemini is not configured: set GOOGLE_GENAI_USE_VERTEXAI + GOOGLE_CLOUD_PROJECT, "
                       "or GEMINI_API_KEY")


def _generate(prompt: str, schema: type):
    """One structured Gemini call. Returns an instance of ``schema``.

    Tries each configured backend in order (Vertex AI, then the API key) and raises the last error
    if all fail; callers fall back to the rule-based parser.
    """
    backends = config.gemini_backends()
    if not backends:
        raise RuntimeError("Gemini is not configured")
    if not spend.left():
        raise RuntimeError("the day's budget for model calls is spent")
    for i, backend in enumerate(backends):
        try:
            return _generate_with(backend, prompt, schema)
        except Exception as exc:
            if i == len(backends) - 1:
                raise
            log.warning("Gemini via %s failed (%s); trying %s", backend, type(exc).__name__, backends[i + 1])
    raise AssertionError("unreachable")


def _generate_with(backend: str, prompt: str, schema: type):
    from google.genai import types

    client = _client(backend)  # keep a reference: the SDK closes its HTTP client when this is collected
    resp = client.models.generate_content(
        model=config.GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=schema, temperature=0.0,
        ),
    )
    spend.add(resp)
    _record_model_version(config.GEMINI_MODEL, backend, resp)
    parsed = getattr(resp, "parsed", None)
    if isinstance(parsed, schema):
        return parsed
    return schema.model_validate(json.loads(resp.text))


# model id -> the model_version its responses last reported. In memory: the API runs one worker.
MODEL_VERSIONS: dict[str, str] = {}


def _record_model_version(model: str, backend: str, resp) -> None:
    """Log the served model version and token use of every call; alert when the version changes.

    Vertex AI exposes only unversioned ids such as ``gemini-3.5-flash-lite``, so Google can swap the
    model behind an id. The alert is a WARNING with a fixed prefix, so a log-based metric can count it.
    """
    version = getattr(resp, "model_version", None) or "unknown"
    usage = getattr(resp, "usage_metadata", None)
    log.info("gemini call model=%s version=%s backend=%s prompt=%s output=%s thoughts=%s", model, version,
             backend, getattr(usage, "prompt_token_count", None), getattr(usage, "candidates_token_count", None),
             getattr(usage, "thoughts_token_count", None))
    previous = MODEL_VERSIONS.get(model)
    if previous is not None and previous != version:
        log.warning("ALERT gemini model version changed: model=%s %s -> %s", model, previous, version)
    MODEL_VERSIONS[model] = version


def from_llm_profile(text: str, out: LLMProfile) -> ProfileDraft:
    notes = list(out.notes)
    home = out.home_market
    if home is None:
        home = "US"
        notes.append("Home market not stated, so we assumed the US.")
    partners: list[str] = []
    for c in out.counterpart_countries:
        n = normalise_country(c)
        if re.fullmatch(r"[A-Z]{2}", n) and n != home and n not in partners:
            partners.append(n)
    good, bad = [], []
    for c in out.hs_codes:
        c = c.strip().replace(".", "")
        (good if re.fullmatch(r"\d{4}", c) and c[:2] in hs.CHAPTERS else bad).append(c)
    if bad:
        notes.append(f"Dropped codes that are not HS-4 headings: {', '.join(bad)}.")
    draft = ProfileDraft(
        raw_text=text, parse_method="gemini", notes=notes, role=out.role, home_market=home,
        counterpart_countries=partners, hs_codes=[HSCodeLabel(code=c) for c in dict.fromkeys(good)][:8],
        sectors=[s for s in out.sectors if s not in ("other",)],
    )
    fill_codes(draft)
    return draft


def parse_profile(text: str) -> ProfileDraft:
    text = text.strip()
    if config.gemini_backend() is None:
        return parse_profile_rules(text)
    try:
        prompt = PROFILE_PROMPT.format(markets=", ".join(config.MARKETS), text=text)
        return from_llm_profile(text, _generate(prompt, LLMProfile))
    except Exception as exc:  # network, quota, schema: never fail the request over it
        log.warning("Gemini profile parse failed, using rules: %s", exc)
        draft = parse_profile_rules(text, method="rules_fallback")
        draft.notes.insert(0, "The language model was unavailable, so a simpler keyword parser read this.")
        return draft


# --- Explorer search -------------------------------------------------------------------------

_INSTRUMENT_RX: list[tuple[str, str]] = [
    (r"anti-?dumping|countervailing|safeguards?|trade (?:defen[cs]e|remed(?:y|ies))|dumping", "trade_defence"),
    (r"export (?:bans?|controls?|restrictions?|curbs?|licen[cs]es?)", "export_barrier"),
    (r"subsid(?:y|ies)", "subsidy"),
    (r"local content|localisation|localization", "localisation_requirement"),
    (r"phytosanitary|sps|tbt|standards?|labell?ing|due diligence|deforestation", "sps_tbt"),
    (r"investment screening|fdi", "fdi_restriction"),
    (r"import (?:bans?|quotas?|licen[cs]es?)|quotas?", "import_barrier"),
]
_STAGE_RX: list[tuple[str, str]] = [
    (r"in force|took effect|takes effect|effective now|implemented", "in_force"),
    (r"passed|approved|adopted|signed|agreed", "passed"),
    (r"proposed|proposals?|draft|investigations?|consultations?", "proposal"),
    (r"rumou?rs?|considering|weighs|mulls|could|may", "rumor"),
]
_LIB_RX = r"liberali[sz]\w*|tariff cuts?|cut tariffs|free trade|fta|zero[- ]duty|eased|lift(?:ed|s)?"
_GENERIC = {"trade", "measure", "measures", "policy", "policies", "news", "risk", "risks", "latest",
            "recent", "event", "update", "updates", "country", "countries", "goods", "product", "products"}


def parse_query_rules(text: str) -> EventFilter:
    low = text.lower()
    used: list[tuple[int, int]] = []

    def take(rx: str) -> re.Match | None:
        m = re.search(rf"(?<![\w-])(?:{rx})(?![\w-])", low)
        if m:
            used.append(m.span())
        return m

    f = EventFilter()
    mentions = _country_mentions(text)
    if mentions:
        f.market = normalise_country(mentions[0][2]) if normalise_country(mentions[0][2]) in LABELS["country"] else "other"
        used.extend((s, e) for s, e, _ in mentions)
    for rx, ig in _INSTRUMENT_RX:
        if take(rx):
            f.instrument_group = ig
            break
    for rx, st in _STAGE_RX:
        if take(rx):
            f.stage = st
            break
    if take(_LIB_RX):
        f.direction = "liberalising"
    codes = hs.codes_for_text(text)
    if codes:
        code = codes[0]
        if len(code) == 4:
            f.hs = code
        else:
            f.sector = hs.sector_of(code)
        for rx, cs in hs._COMPILED:
            if code in cs:
                for m in rx.finditer(low):
                    used.append(m.span())
    rest = "".join(ch if not any(s <= i < e for s, e in used) else " " for i, ch in enumerate(low))
    words = [w for w in re.findall(r"[a-z0-9]+", rest) if w not in _GENERIC]
    q = " ".join(w for w in words if tokens(w))
    f.q = q or None
    return f


QUERY_PROMPT = """Turn this search over trade-policy events into filters. Leave a filter null unless the \
search clearly asks for it. market is a country code that is either the implementer or affected; use it for \
"in the EU" or "on China". Put any remaining specific keywords in q (not words like "trade" or "news").

Search: \"\"\"{query}\"\"\"
"""


def parse_query(query: str) -> tuple[EventFilter, str]:
    query = query.strip()
    if config.gemini_backend() is None:
        return parse_query_rules(query), "rules"
    try:
        f = _generate(QUERY_PROMPT.format(query=query), EventFilter)
        if f.hs and not re.fullmatch(r"\d{2}(\d{2})?", f.hs):
            f.hs = None
        return f, "gemini"
    except Exception as exc:
        log.warning("Gemini query parse failed, using rules: %s", exc)
        return parse_query_rules(query), "rules_fallback"


SECTORS: tuple[str, ...] = values(Sector)
