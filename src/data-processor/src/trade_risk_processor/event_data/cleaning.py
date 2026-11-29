"""Conservative cleanup of extracted article text, and text quality flags. Pure: no I/O, no extra dependencies.

trafilatura returns one paragraph per line. clean() only drops whole lines that a rule identifies as not being article
content, and records each one with its line index and rule, so the raw text stays recoverable and the decision
auditable:

    cleaned == "\\n".join(line for i, line in enumerate(raw.split("\\n")) if i not in removed)

Lines are never edited, so dates, figures, quotes and policy details inside a kept paragraph are never touched. Rules
that match wording only apply to short lines (cfg["max_rule_words"]; author biographies up to 90 words, legal footers up
to 60 words among the last lines), so an article paragraph that mentions a newsletter or a subscription is kept. Rules,
first match wins:

- title_line: the headline or the page title again (both are stored separately);
- url_line, contact_line, timestamp_line: a line that is only a URL, an e-mail address or phone number, or a date/time;
- subscription_prompt, site_promo: newsletter and subscription prompts, the site's app and news promotions;
- navigation, related_link, teaser_list: "Read more", breadcrumbs, "RELATED: ..." links, lists of truncated teasers;
- byline, author_profile: "By ..." lines and author biographies;
- legal_footer: copyright and disclaimer lines among the last lines;
- metadata_block: a run of short label lines (tags, site names) around dropped URL, contact or timestamp lines;
- keyword_line: a lowercase comma-separated tag list;
- repeated_passage: a line whose words nearly all appear, in the same 5-word context, in later kept lines; applied
  last, so the content of a dropped copy is still in the cleaned text.
"""

import re

from trade_risk_processor.layer1_eval.rules import NON_ALNUM, clean_title

RULES = ("title_line", "url_line", "contact_line", "timestamp_line", "subscription_prompt", "site_promo",
         "navigation", "related_link", "teaser_list", "byline", "author_profile", "legal_footer", "metadata_block",
         "keyword_line", "repeated_passage")
EVIDENCE = {"url_line", "contact_line", "timestamp_line"}     # what makes a run of short lines a metadata block


def _rx(*ps: str, flags=re.IGNORECASE) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in ps), flags)


URL = re.compile(r"^(?:https?://|www\.)\S+$", re.IGNORECASE)
CONTACT = _rx(r"^[\w.+-]+@[\w-]+(?:\.[\w-]+)+$", r"^\[email\W*protected\]$", r"^\+?\(?\d[\d\s().-]{6,}\d$")
_MONTH = r"jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|" \
         r"september|october|november|december"
_DAY = r"mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
TIMESTAMP = re.compile(rf"(?:\d{{1,4}}(?:st|nd|rd|th)?|(?:{_MONTH})\.?|(?:{_DAY})\.?|gmt|utc|[ecmp][sd]t|ist|cet|cest|"
                       rf"bst|[ap]\.?m\.?|t(?=\d)|z|updated|published|posted|last|on|at|[\s,:/.()\-–+|])+",
                       re.IGNORECASE)
TIMESTAMP_NEEDS = re.compile(rf"\b(?:19|20)\d{{2}}|\d{{1,2}}:\d{{2}}|\b(?:{_MONTH})\b", re.IGNORECASE)
# Prompts address the reader ("Sign up to our ...", "... straight to your inbox"); an article sentence that mentions a
# newsletter or subscribing ("groups that sign up members through a weekly newsletter") does not match.
SUBSCRIPTION = _rx(r"(?:^|[.!?]\s+)sign up (?:to|for) (?:our|the)\b.*\bnewsletters?\b",
                   r"\b(?:straight|direct(?:ly)?) to your inbox\b", r"^subscribe (?:now|today)\b",
                   r"^subscribe to (?:our |the |this )?[\w' ]*\b(?:newsletter|prime|premium|plus|e-?paper)\b",
                   r"\bour (?:daily|weekly|free)(?: \w+)? (?:e-?mail|newsletter)\b")
SITE_PROMO = _rx(r"^\(?catch all the\b.*\bnews\b", r"^discover the latest\b.*\bnews\b",
                 r"^find the best of\b.*\bin one place\b", r"^stay on top of the latest\b",
                 r"\bdownload (?:the )?[\w ]*\bapp\b", r"^publish news of your business\b",
                 r"\bexceeded the limit to bookmark\b", r"^listen to this article\b")
NAV_LINES = {"advertisement", "read article", "read more", "read full article", "read full story", "continue reading",
             "more", "more information", "recommended", "recommended stories", "related", "related stories",
             "related articles", "stories you might be interested in", "you may also like", "also read", "share",
             "share this", "share this article", "about the author", "view profile"}
NAVIGATION = _rx(r"^(?:read|view) (?:the )?(?:original|full) (?:article|story|press release)\b",
                 r"^more (?:top )?(?:reads|stories|news) from\b", r"^visit us at\b", r"(?:\S\s*[›»]\s*\S.*){2}")
EXCERPT_LINK = _rx(r"^(?:read article|read full (?:article|story)|continue reading|read more at)\b")
RELATED = _rx(r"^(?:related|also read|read also|see also|read more|more|watch|recommended)\s*:")
TEASER = re.compile(r"(?:\.\.\.|…)$")
BYLINE = re.compile(r"^(?i:by) [A-Z][\w.'’-]*(?: [A-Z][\w.'’-]*){0,4}(?: (?i:for) [\w.' -]+)?$")
AUTHOR = _rx(r"^what i cover\b", r"\(view profile\)")
AUTHOR_BIO = re.compile(r"^[A-Z][\w.'’-]+(?: [A-Z][\w.'’-]+){0,3} (?:is|has been) (?:an? |the )?(?:[\w-]+ ){0,5}"
                        r"(?:journalist|reporter|writer|editor|correspondent|columnist|content manager|contributor)\b")
LEGAL = _rx(r"©", r"\bcopyright\b.*\b(?:19|20)\d{2}\b", r"\ball rights reserved\b", r"\bviews expressed (?:in|here)\b",
            r"\bopinions expressed in\b", r"\bdoes not take collective positions\b",
            r"\bintended to provide a general guide\b", r"\bnot (?:a comprehensive treatment|legal advice)\b")
PAYWALL = _rx(r"\bsubscribe to (?:the )?[\w' ]*\b(?:prime|premium)\b", r"\b(?:subscribe|register|sign in|log in) to "
              r"(?:continue|read|unlock)\b", r"\bto continue reading\b", r"\bsubscribers? only\b",
              r"\balready a subscriber\b", r"\bthis (?:article|story|content) is (?:only )?(?:for|available to) "
              r"(?:paid )?(?:subscribers|members)\b")
PAYWALL_MARKUP = re.compile(rb'"isAccessibleForFree"\s*:\s*"?(?:false|https?://schema\.org/False)\b', re.IGNORECASE)
# Phrases that suggest navigation, consent or paywall text in a line (flags only; nothing is removed for them)
BOILERPLATE = {name: re.compile(p, re.IGNORECASE) for name, p in {
    "subscribe": r"\bsubscribe\b|\bsubscription\b", "sign_in": r"\bsign (?:in|up)\b|\blog ?in\b",
    "cookies": r"\bcookies?\b", "newsletter": r"\bnewsletter\b", "advertisement": r"\badvertisement\b",
    "all_rights_reserved": r"all rights reserved", "read_more": r"\bread more\b|\brelated (?:articles|stories)\b",
    "share": r"\bshare (?:this|on)\b", "javascript": r"\benable javascript\b|\bjavascript is disabled\b",
}.items()}


def markers(text: str | None) -> list[str]:
    return sorted(k for k, p in BOILERPLATE.items() if text and p.search(text))


def _tokens(s: str | None) -> list[str]:
    return NON_ALNUM.sub(" ", clean_title(s).lower()).split()


def _is_title(line: str, titles: list[set]) -> bool:
    w = set(_tokens(line))
    return bool(w) and any(len(w & t) / len(w | t) >= 0.8 and len(w) <= len(t) + 2 for t in titles)


def _short_label(line: str) -> bool:
    """A line that could be a tag, label or site name: few words, no digits, no sentence end, not a list item."""
    return (len(line.split()) <= 4 and not re.search(r"\d", line) and not re.search(r"[.!?:\"”]$", line)
            and not line.startswith("- "))


def _shingles(line: str, k: int) -> set:
    w = _tokens(line)
    return {" ".join(w[i:i + k]) for i in range(max(len(w) - k + 1, 1))}


def coverage(line: str, later: set, k: int) -> float:
    """Share of the line's words inside one of its k-word shingles that is in later (robust to paragraphs that the
    page glued together, where only the shingles across the joint are new)."""
    w = _tokens(line)
    cov = [False] * len(w)
    for i in range(len(w) - k + 1):
        if " ".join(w[i:i + k]) in later:
            cov[i:i + k] = [True] * k
    return sum(cov) / len(w) if w else 0.0


def _line_rule(i: int, line: str, n: int, titles: list[set], teasers: int, cfg: dict) -> str | None:
    words = len(line.split())
    low = line.lower().strip(" :.-–—")
    short = words <= cfg["max_rule_words"]
    if _is_title(line, titles):
        return "title_line"
    if URL.match(line):
        return "url_line"
    if CONTACT.match(line):
        return "contact_line"
    if words <= 12 and TIMESTAMP.fullmatch(line) and TIMESTAMP_NEEDS.search(line):
        return "timestamp_line"
    if words <= 90 and (AUTHOR.search(line) or AUTHOR_BIO.match(line)):
        return "author_profile"
    if i >= n - cfg["footer_lines"] and words <= 60 and LEGAL.search(line):
        return "legal_footer"
    if not short:
        return None
    if SUBSCRIPTION.search(line):
        return "subscription_prompt"
    if SITE_PROMO.search(line):
        return "site_promo"
    if low in NAV_LINES or NAVIGATION.search(line):
        return "navigation"
    if words <= 25 and RELATED.match(line):
        return "related_link"
    if teasers >= 2 and words <= 30 and TEASER.search(line):
        return "teaser_list"
    if words <= 8 and BYLINE.match(line):
        return "byline"
    return None


def clean(raw: str, headline: str | None, page_title: str | None, cfg: dict) -> dict:
    """{"text": cleaned text or None, "removed": [{"line", "rule"}] by line index}. cfg: config.CLEAN."""
    lines = raw.split("\n")
    n = len(lines)
    titles = [set(_tokens(t)) for t in (headline, page_title) if _tokens(t)]
    teasers = sum(len(ln.split()) <= 30 and bool(TEASER.search(ln)) for ln in lines)
    rule: dict[int, str] = {}
    after_author = False
    for i, line in enumerate(lines):
        r = _line_rule(i, line, n, titles, teasers, cfg)
        if r is None and after_author and len(line.split()) < 20:      # the profile under "About the Author"
            r = "author_profile"
        after_author = (r is not None and line.lower().strip(" :") == "about the author") or \
            (after_author and r == "author_profile")
        if r:
            rule[i] = r

    # metadata_block: runs of short label lines and dropped lines, with URL, contact or timestamp lines in them
    i = 0
    while i < n:
        j = i
        while j < n and (j in rule or _short_label(lines[j])):
            j += 1
        run = range(i, j)
        if len(run) >= cfg["block_min_lines"] and sum(rule.get(k) in EVIDENCE for k in run) >= 2:
            for k in run:
                rule.setdefault(k, "metadata_block")
        i = max(j, i + 1)

    for i, line in enumerate(lines):
        items = [s.strip() for s in line.split(",")]
        if i not in rule and len(items) >= 4 and all(0 < len(s.split()) <= 3 for s in items) and \
                line == line.lower() and not re.search(r"[\d.!?]$", line):
            rule[i] = "keyword_line"

    # repeated_passage: backwards, against the kept lines after it (so one copy always stays)
    later_lines: set = set()
    later: set = set()
    for i in range(n - 1, -1, -1):
        if i in rule:
            continue
        k = cfg["repeat_shingle"]
        if lines[i] in later_lines or (len(lines[i].split()) >= cfg["repeat_min_words"] and
                                       coverage(lines[i], later, k) >= cfg["repeat_coverage"]):
            rule[i] = "repeated_passage"
        else:
            later_lines.add(lines[i])
            later |= _shingles(lines[i], k)
    text = "\n".join(ln for i, ln in enumerate(lines) if i not in rule)
    return {"text": text or None, "removed": [{"line": i, "rule": rule[i]} for i in sorted(rule)]}


def restore(raw: str, removed: list[dict]) -> str | None:
    """The cleaned text, rebuilt from the raw text and the removed lines (what clean() returned)."""
    drop = {r["line"] for r in removed}
    return "\n".join(ln for i, ln in enumerate(raw.split("\n")) if i not in drop) or None


def quality(raw: str | None, cleaned: dict | None, html: bytes | None, status: str, cfg: dict) -> dict:
    """Quality indicators of an extracted text, beside its status (which they never change), with the reasons in
    quality_notes. cfg: config.QUALITY.

    short_text: ok, but fewer than short_words words (wire briefs are often this short and valid).
    partial_text: fewer than partial_max_words words and a sign that the page shows only part of the article: paywall
      markup (schema.org isAccessibleForFree false), a paywall phrase, or an excerpt link ("Read Article") as the
      last line. Paywall markup alone counts only under short_words: metered sites mark full-text pages too.
    boilerplate_suspected: what the cleanup may have left: boilerplate phrases on short kept lines, a large share of
      the raw words removed as boilerplate, kept lines that end like teasers, or kept lines after an author biography
      (usually the site's other stories).
    """
    out = dict.fromkeys(("short_text", "partial_text", "boilerplate_suspected", "quality_notes",
                         "residual_markers"))
    if not raw or cleaned is None:
        return out
    raw_lines = raw.split("\n")
    dropped = {r["line"]: r["rule"] for r in cleaned["removed"]}
    lines = (cleaned["text"] or "").split("\n") if cleaned["text"] else []
    words = sum(len(ln.split()) for ln in lines)

    signs = []
    if html is not None and PAYWALL_MARKUP.search(html):
        signs.append("paywall_markup")
    if PAYWALL.search(raw):
        signs.append("paywall_phrase")
    last = raw_lines[-1].strip()
    if EXCERPT_LINK.match(last) or any(EXCERPT_LINK.match(raw_lines[i].strip()) for i, r in dropped.items()
                                       if r == "navigation" and i >= len(raw_lines) - 2):
        signs.append("excerpt_link")
    partial = words < cfg["partial_max_words"] and any(s != "paywall_markup" for s in signs) or \
        words < cfg["short_words"] and "paywall_markup" in signs
    short = status == "ok" and words < cfg["short_words"]

    residual = sorted({m for ln in lines if len(ln.split()) <= cfg["marker_line_words"] for m in markers(ln)})
    removed_share = sum(len(raw_lines[i].split()) for i, r in dropped.items()
                        if r not in ("title_line", "repeated_passage")) / max(len(raw.split()), 1)
    teasers = sum(bool(TEASER.search(ln)) and len(ln.split()) <= 30 for ln in lines)
    bio = [i for i, r in dropped.items() if r == "author_profile" and AUTHOR_BIO.match(raw_lines[i])]
    after_bio = sum(i not in dropped for i in range(bio[0] + 1, len(raw_lines))) if bio else 0
    notes = signs + [f"short:{words}"] * short + [f"residual_marker:{m}" for m in residual] + \
        [f"heavy_cleanup:{removed_share:.2f}"] * (removed_share >= cfg["heavy_cleanup_share"]) + \
        [f"teaser_lines:{teasers}"] * (teasers > 0) + [f"lines_after_author_bio:{after_bio}"] * (after_bio >= 2)
    suspected = bool(residual) or removed_share >= cfg["heavy_cleanup_share"] or teasers > 0 or after_bio >= 2
    return {"short_text": short, "partial_text": partial, "boilerplate_suspected": suspected,
            "quality_notes": notes, "residual_markers": residual}
