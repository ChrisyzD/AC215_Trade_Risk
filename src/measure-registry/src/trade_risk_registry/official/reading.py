"""A model reads one official document: its step, legal basis, countries, goods, rates, dates and the documents it
acts on (docs/official-verification/PLAN_READING.md). A pilot: official-build does not call this module, and no
reading goes into documents.parquet or measures.json.

- Input: the text the registry holds for the document (the Federal Register text, the White House or CSMS page, the
  text of each attached file), with its lines kept so that tables stay readable. A document longer than PART_CHARS is
  read in parts; each later part carries the start of the document, and of its attachment, for context.
- Output: one JSON answer per part (SCHEMA), every value with the words it was read from; the parts are merged.
- The check (check): every code, rate and date of an answer must be in the document's text: a code's digits (dots
  and spaces ignored), a rate's number, a date in a form the rules read ('July 24, 2026', 'Sept. 2, 2025'). A value
  that is not found is dropped and counted. Quotes are checked too, as the verify agent checks them, but a missing
  quote drops nothing: it is reported.
- Cache: one file per part, keyed by the part's text, the model and the prompt's fingerprint. A document does not
  change once published, so a reading is made once.
- Two versions of the instructions. reading-v1 asks for everything, codes written out. reading-v2 (after the pilot,
  tests/eval/reading/PILOT.md) asks only for what the model read better than the rules: countries, each goods list's
  role with its first and last code (the codes stay with the rules: list_codes), rates and dates. Its check (check2)
  holds a rate's number and a date to their own quote, and the quote to the text, in order. reading-v3 asks the
  same fields as v2, by the labels' guideline (tests/eval/reading/GUIDELINE.md v1): zero rates are rates and a list
  kept at a zero rate is covered, a rate can be conditional, a country is exempt only when all its goods are out, and
  the kinds of date follow the guideline's. It is checked as v2 is. reading-v4 is v3 with the conventions the
  development labels showed where the guideline is silent (SYSTEM_V4 is written as its edits of v3).
- Vertex AI only (Application Default Credentials, GOOGLE_CLOUD_PROJECT as quota project), the `us` multi-region
  endpoint by default (on 2026-12-06 `global` was erratic), temperature 0. Every call is written to a ledger with its
  tokens and price, and no call is made once the ledger's total reaches the cap.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import threading
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from ..parse import _MONTH, _to_date

log = logging.getLogger(__name__)

V1, V2, V3, V4 = "reading-v1", "reading-v2", "reading-v3", "reading-v4"
PROMPT_VERSION = V4             # what a Reader asks unless told otherwise: the variant chosen for the test
MODEL = "gemini-3.8-flash"
LOCATION = "us"
THINKING = "LOW"
MAX_OUTPUT_TOKENS = 65536
PART_CHARS = 100_000          # about 25,000 tokens of text in one call
PART_CHARS_V2 = 300_000       # reading-v2 writes no long lists out, so a document is read whole: about 75,000 tokens
CONTEXT_CHARS = 40_000        # the start of the document given with each later part: where the body says what an
                              # annex is for ("shall not apply to ... Annex II"), which the annex itself may not say
ATTACHMENT_CONTEXT = 3_000    # the start of an attachment (its heading and note) given with each of its later pieces
TIMEOUT_S = 300.0             # a long list takes minutes to write
RETRY_AFTER_S = (2.0, 6.0)
RETRY_QUOTA_S = (5.0, 15.0, 30.0)
# USD per million tokens, Vertex AI online calls on the global endpoint (the processor's table, read from the Cloud
# Billing Catalog 2026-11-28); thinking is billed as output; a regional or multi-region endpoint costs 10% more.
# Prices double on 2027-01-01.
PRICES = {"gemini-3.8-flash": {"in": 1.50, "cached_in": 0.15, "out": 7.50},
          "gemini-3.5-flash-lite": {"in": 0.30, "cached_in": 0.03, "out": 2.50}}
REGIONAL_FACTOR = 1.10

STEPS = ["initiates", "proposes", "decides", "sets_start", "suspends", "ends", "filing_guidance", "none"]
BASES = ["section_232", "section_301", "section_201", "section_122", "section_338", "ieepa", "antidumping",
         "countervailing", "export_controls", "other"]
DATE_KINDS = ["effective", "in_transit_cutoff", "end", "hearing", "comments_close", "hearing_requests_close",
              "determination_due", "other"]
RELATIONS = ["amends", "suspends", "ends", "implements", "continues", "corrects", "other"]

SYSTEM = """You read one official United States trade document and report what it states, as JSON in the given schema. \
The document is a Federal Register notice; a presidential proclamation, executive order or memorandum; a CBP message to \
importers; or one of these with the files attached to it (annexes, lists of tariff lines).

A long document is given in parts. Then you read one part, with the start of the document (and of the attachment) \
for context only: report what the part you are reading states, and the step and legal basis from the start.

General rules
- Report only what this document itself states. No outside knowledge; nothing taken from earlier actions it mentions.
- Every value has a quote: words copied exactly from the document, as few as show the value (at most 30 words). Use \
"..." to leave words out. Leave out a value you cannot quote.
- A program checks every code, rate and date you give against the document's text and drops what it cannot find: \
copy codes as written, give the number a rate is written with, and give only dates the text writes.
- A field the document does not state stays empty.

Fields
1. step: what the document does to the measure (the duty, the import restriction or the investigation) it is about.
   - initiates: starts an investigation or a review (a Section 232 or 301 investigation, an antidumping or \
countervailing duty initiation, the USITC's institution of an investigation).
   - proposes: proposes an action or a change to one, for comment; or makes a preliminary determination.
   - decides: decides an action or a change to one: imposes, raises, lowers, extends or modifies duties, quotas or \
import restrictions, adds or removes goods; a final affirmative determination; an antidumping or countervailing duty order.
   - sets_start: only sets or changes when an action starts (a delay, a pause, a new effective date).
   - suspends: suspends an action for a time.
   - ends: ends, revokes or terminates an action or an investigation; a negative final determination.
   - filing_guidance: tells importers how to enter, classify, report or pay under an action already decided (most CBP \
messages and CBP implementation notices).
   - none: none of these (a hearing schedule, a postponed deadline, a correction, a procedure, a request for comments \
on an action already in place).
   If it does several, give the one that matters most to an importer.
2. legal_basis: the laws it acts under (section_232, section_301, section_201, section_122, section_338, ieepa, \
antidumping, countervailing, export_controls, other), each with its quote.
3. countries: each country whose goods the measure falls on (role subject) or that the document exempts from it \
(role exempt), as an ISO 3166-1 alpha-2 code (EU for the European Union). all_partners is true when the measure falls \
on goods of every country.
4. goods: each list of tariff classification codes the document gives, with what the list does:
   - covered: goods the measure applies to (codes inserted or added; the codes of an antidumping or countervailing \
duty case's scope).
   - exempt: goods the duties do not apply to (an exclusion, an exception, a list "not covered").
   - removed: codes taken off an earlier list ("deleting", "no longer subject").
   For each list: role; under_heading, the chapter 99 heading the list sits under ("9903.03.14"), else ""; quote, the \
words that say what the list does; codes, every code of the list exactly as written ("8703.23.01", "0508.00.00", \
"8711", "9903.01.25"), all of them, in order. Chapter 99 numbers the document creates, uses or deletes for the duties \
form a list too. Leave out a code that only describes a product ("other than of heading 6203.41.25") and a section of \
a regulation ("5 CFR 1320.13").
   product: the goods the measure covers, in the document's words, short ("chassis and subassemblies thereof").
5. rates: each ad valorem duty rate, in percent: rate_percent (the number as written); applies_to (the country, \
product or company it applies to, in the document's words, or "all"); applies_to_kind (country, product, company, \
all, other); status: sets (this document imposes, determines or changes it: for antidumping and countervailing duties, \
the margins and subsidy rates it determines, preliminary or final, and the cash deposit rates), proposes (proposed \
for comment), mentions (an earlier or another rate given for context). Leave out amounts per unit (dollars per kilogram).
6. dates: the dates the document sets or states for the measure, each with date (YYYY-MM-DD), time as written if any \
("12:01 a.m. eastern daylight time"), what (a few words) and quote. Kinds:
   - effective: when the action, its duties or the notice take effect or apply ("on or after 12:01 a.m. eastern time \
on ...", "Applicable ...", "effective ...").
   - in_transit_cutoff: the last day goods already in transit may enter at the earlier rate.
   - end: when the duties or the action end or expire.
   - hearing: a public hearing (its first day).
   - comments_close: the last day for written comments (rebuttal comments too: give each).
   - hearing_requests_close: the last day to ask to appear at a hearing.
   - determination_due: the day a determination is due (say whose, in what).
   - other: another deadline or scheduled step (say which, in what).
   Leave out dates of past events (the signature, earlier notices, the filing of a petition).
7. other_documents: the documents or actions this document amends, suspends, ends, implements, continues or \
corrects, as written ("Proclamation 10896", "Executive Order 14257", "90 FR 9817", "CSMS # 65829726", "A-570-123"), \
with the relation and a quote. Only those it acts on, not every document it mentions.
8. notes: one sentence on anything that kept you from reading a field (a table printed as an image, a list cut off), \
else ""."""

_Q = {"type": "string", "description": "Words copied exactly from the document."}
_S = {"type": "string"}
SCHEMA = {
    "type": "object",
    "properties": {
        "step": {"type": "object", "properties": {"value": {"type": "string", "enum": STEPS}, "quote": _Q},
                 "required": ["value", "quote"]},
        "legal_basis": {"type": "array", "items": {
            "type": "object", "properties": {"basis": {"type": "string", "enum": BASES}, "quote": _Q},
            "required": ["basis", "quote"]}},
        "countries": {"type": "array", "items": {
            "type": "object", "properties": {"country": _S, "role": {"type": "string", "enum": ["subject", "exempt"]},
                                             "quote": _Q},
            "required": ["country", "role", "quote"]}},
        "all_partners": {"type": "object", "properties": {"value": {"type": "boolean"}, "quote": _Q},
                         "required": ["value", "quote"]},
        "goods": {"type": "array", "items": {
            "type": "object", "properties": {
                "role": {"type": "string", "enum": ["covered", "exempt", "removed"]}, "under_heading": _S,
                "quote": _Q, "codes": {"type": "array", "items": _S}},
            "required": ["role", "under_heading", "quote", "codes"]}},
        "product": {"type": "object", "properties": {"words": _S, "quote": _Q}, "required": ["words", "quote"]},
        "rates": {"type": "array", "items": {
            "type": "object", "properties": {
                "rate_percent": {"type": "number"}, "applies_to": _S,
                "applies_to_kind": {"type": "string", "enum": ["country", "product", "company", "all", "other"]},
                "status": {"type": "string", "enum": ["sets", "proposes", "mentions"]}, "quote": _Q},
            "required": ["rate_percent", "applies_to", "applies_to_kind", "status", "quote"]}},
        "dates": {"type": "array", "items": {
            "type": "object", "properties": {
                "kind": {"type": "string", "enum": DATE_KINDS}, "date": {**_S, "description": "YYYY-MM-DD"},
                "time": _S, "what": _S, "quote": _Q},
            "required": ["kind", "date", "time", "what", "quote"]}},
        "other_documents": {"type": "array", "items": {
            "type": "object", "properties": {"ref": _S, "relation": {"type": "string", "enum": RELATIONS},
                                             "quote": _Q},
            "required": ["ref", "relation", "quote"]}},
        "notes": _S,
    },
    "required": ["step", "legal_basis", "countries", "all_partners", "goods", "product", "rates", "dates",
                 "other_documents", "notes"],
}

SYSTEM_V2 = """You read one official United States trade document and report what it states, as JSON in the given \
schema. The document is a Federal Register notice; a presidential proclamation, executive order or memorandum; or a \
CBP message to importers. Files attached to it (annexes, lists of tariff lines) follow its text, each under a line \
"===== attachment <name> =====".

A very long document is given in parts. Then you read one part, with the start of the document (and of the \
attachment) for context only: report what the part you are reading states.

General rules
- Report only what this document itself states or does. No outside knowledge, and nothing from an earlier or another \
action that it mentions as background.
- Every value has a quote: words copied exactly from the document, as few as show the value (at most 30 words). Use \
"..." to leave words out. Leave out a value you cannot quote.
- A program checks your answer against the document's text and drops what it cannot find. A rate's number and a date \
must be written in their own quote; a code must be in the text as you give it.
- A field the document does not state stays empty.

Fields
1. countries: each country whose goods the measure falls on (role subject) or that the document exempts from it \
(role exempt), as an ISO 3166-1 alpha-2 code (EU for the European Union). When an annex gives a row per country, give \
every one. In an investigation, the country investigated is subject. all_partners is true when the measure falls on \
goods of every country.
2. goods: each list of tariff classification codes (HTS headings, subheadings or statistical lines) that the document \
gives together for one purpose: an annex, a paragraph or subdivision of a note, an attached file, the scope of an \
antidumping or countervailing duty case. Describe each list; do not copy long lists out.
   - role, by what holds for the goods once this document applies:
     covered: the measure applies to them (codes inserted or added; the scope of a case; codes taken off an exemption \
list, which so become subject to the duties).
     exempt: the measure's duties do not apply to them although they otherwise would (an exclusion, an exception, a \
list "not covered", goods "excluded from the scope", a list given a rate of zero).
     removed: codes the document takes off the measure's coverage (deleted from a list of covered goods, "no longer \
subject").
   - under_heading: the chapter 99 heading the list sits under ("9903.03.14"), else "".
   - where: where the list is ("Annex II", "U.S. note 2(v)(iii)", "attachment <name>", "scope").
   - quote: the words that say what the list does.
   - count: how many codes the list has (your best count).
   - first_code, last_code: the first and the last code of the list, exactly as written.
   - codes: every code as written when the list has 40 or fewer, else empty.
   - continued: true only when the part you read starts in the middle of this list.
   Give every list. An annex or an attached file often holds several, one for each note, subdivision or heading: each \
is its own entry, however long the file is. Not a list: chapter 99 headings themselves; a code that only describes a \
product ("other than of heading 6203.41.25"); a section of a regulation ("19 CFR 351.204"); a list of an earlier action \
quoted as background.
3. rates: each ad valorem duty rate, in percent, that the document itself sets, determines, changes or proposes.
   - rate_percent: the number as written. quote: the words that give the rate, with its number in them (for a row of \
a table, copy the row: its name and its number).
   - applies_to: the country, product or company it applies to, in the document's words, or "all". applies_to_kind: \
country, product, company, all, other.
   - status: sets; proposes (proposed for comment); mentions (only when you cannot tell whether the document sets the \
rate or gives it for context).
   - One entry for each rate and what it applies to. A table with a rate for each country or company: one entry for \
each row. Rates by year: one for each year. A table of more than 60 rows, or one with a rate for each tariff line: one \
entry for each distinct rate, where applies_to names the table and what its rows are.
   - Antidumping and countervailing duties: the margins and subsidy rates the document determines, preliminary or \
final, and the "all others" rate; a cash deposit rate that differs is its own entry.
   - A rate that is changed ("from 25 percent to 50 percent"): the new rate only.
   Leave out: a rate of an earlier or another action given for context; a statistic (an import share, a growth figure, \
another country's tariff, an MFN average); a ceiling in a statute ("up to 15 percent") unless the document sets its \
rate there; a share used as a condition ("at least 20 percent U.S. content"); an amount per unit (dollars per \
kilogram); a rate of zero.
4. dates: the dates the document sets or states, looking forward, for the action it carries out: date (YYYY-MM-DD), \
time as written if any ("12:01 a.m. eastern daylight time"), what (a few words: what happens, to which goods) and a \
quote with the date written in it. Kinds:
   - effective: when the action, its duties or a change to them starts to apply. Several starts: one entry each. A \
notice that applies from its publication and writes that day ("Applicable March 7, 2025") has that date.
   - in_transit_cutoff: the day written for goods already in transit (loaded before it, or entered before it).
   - end: when the duties stop, or when the relief this document grants stops (an exclusion, a suspension, a quota). \
what names the thing that ends.
   - hearing: a public hearing (its first day).
   - comments_close: the last day for written comments (rebuttal comments are their own entry).
   - hearing_requests_close: the last day to ask to appear at a hearing.
   - determination_due: the day a determination is due (what says whose and which).
   - other: any other deadline or scheduled step (a conference, briefs due, a vote), and the start or end of something \
that is only a part of the action (an offset programme, a reporting requirement).
   Only a date the document writes as a date: leave out a deadline given as a count of days. Leave out past events \
(the signature, the publication, a petition's filing, a period of investigation) and the start or deadline of an \
earlier or another action mentioned as background. A date the document states for the action it carries out counts \
even when an earlier document set it first.
5. notes: one sentence on anything that kept you from reading a field (a table printed as an image, a list cut off, \
an attached file that is named but not given), else ""."""

SCHEMA_V2 = {
    "type": "object",
    "properties": {
        "countries": SCHEMA["properties"]["countries"],
        "all_partners": SCHEMA["properties"]["all_partners"],
        "goods": {"type": "array", "items": {
            "type": "object", "properties": {
                "role": {"type": "string", "enum": ["covered", "exempt", "removed"]}, "under_heading": _S,
                "where": _S, "quote": _Q, "count": {"type": "integer"}, "first_code": _S, "last_code": _S,
                "codes": {"type": "array", "items": _S}, "continued": {"type": "boolean"}},
            "required": ["role", "under_heading", "where", "quote", "count", "first_code", "last_code", "codes",
                         "continued"]}},
        "rates": SCHEMA["properties"]["rates"],
        "dates": SCHEMA["properties"]["dates"],
        "notes": _S,
    },
    "required": ["countries", "all_partners", "goods", "rates", "dates", "notes"],
}

SYSTEM_V3 = """You read one official United States trade document and report what it states, as JSON in the given \
schema. The document is a Federal Register notice; a presidential proclamation, executive order or memorandum; a CBP \
message to importers; or a USTR release. Its first lines (title, source, dates, citation) are what the publisher says \
about it, and are part of it. Files attached to it (annexes, lists of tariff lines) follow its text, each under a line \
"===== attachment <name> =====".

A very long document is given in parts. Then you read one part, with the start of the document (and of the \
attachment) for context only: report what the part you are reading states.

General rules
- Report only what this document itself states or does. No outside knowledge, and nothing from an earlier or another \
action that it mentions only as background.
- A document that carries out an earlier action (a CBP message, an implementing notice, an amendment) is read for what \
it states about that action: the rates, dates, countries and lists it gives for the action it carries out are reported \
as if it set them.
- Every value has a quote: words copied exactly from the document, as few as show the value (at most 30 words). Use \
"..." to leave words out. For a row of a table, copy the row's cells in reading order with " | " between them. Leave \
out a value you cannot quote.
- A program checks your answer against the document's text and drops what it cannot find. A rate's number and a date \
must be written in their own quote; a code must be in the text as you give it.
- Said twice, reported once: a rate, date or list that the document gives in two places (the body and an annex, a \
summary and the formal text) is one value. Quote the formal place: the operative text, or the annex that changes the \
tariff schedule.
- A field the document does not state stays empty.

Fields
1. countries: each country whose goods the document's action is on (role subject), or that the document takes out of \
it (role exempt), as an ISO 3166-1 alpha-2 code. The action can be a duty, or an investigation or proposal that may \
lead to one: the countries investigated are subject.
   - exempt only when all of the country's goods are out of the measure, for now or for good ("shall not apply to \
products of Canada"). When only some of its goods are out (goods that qualify under the USMCA, goods under another \
order), the country stays subject.
   - EU for the European Union; its member states only when the document names them one by one. HK and MO when the \
document names Hong Kong or Macau.
   - When an annex gives a row per country, give every one.
   - Never the United States (US-origin goods and US content are conditions, not countries), and not a country named \
only as background (it retaliated, it is negotiating, an earlier action concerned it).
   - all_partners is true when the measure falls on goods of every country (with or without exemptions). Then \
still give each country the document names for a treatment of its own (a rate of its own, some of its goods out): \
subject, or exempt when all of its goods are out.
2. goods: each list of tariff classification codes (HTS headings, subheadings or statistical lines: 4 to 10 digits) \
that the document gives together for one purpose: an annex, a paragraph or subdivision of a note, an attached file, \
the scope of an antidumping or countervailing duty case. Describe each list; do not copy long lists out.
   - role, by what holds for the goods once this document applies:
     covered: the action applies to them, at whatever rate, a rate of zero included: codes inserted or added; the \
scope of a case; codes taken off an exemption list, which so become subject to the duties; goods the document keeps \
under the action at a zero rate ("subject to the section 232 zero tariff").
     exempt: the action does not apply to them at all, although it otherwise would: an exclusion, an exception, a \
list "not covered by this proclamation", goods "excluded from the scope".
     removed: codes the document takes off the measure's coverage (deleted from a list of covered goods, "no longer \
subject").
   - under_heading: the chapter 99 heading the list sits under ("9903.03.14"), else "". A range of headings as the \
document writes it ("9903.01.43-9903.01.75").
   - where: where the list is ("Annex II", "section 3(b)", "attachment <name>", "scope").
   - quote: the words that say what the list does.
   - count: how many codes the list has (your best count).
   - first_code, last_code: the first and the last code of the list as they stand in the text, read from top to \
bottom, exactly as written. Where a table that ran down its columns is printed row by row, the codes do not ascend: \
still take the first and the last in the text.
   - codes: every code as written when the list has 40 or fewer, else empty.
   - continued: true only when the part you read starts in the middle of this list.
   One list for one purpose. The same codes given more than once for the same treatment (a formal list and an \
informational copy of it; the same list repeated by several notes that do the same thing) are one list, at the formal \
place. The same codes given under different treatments (another heading, another rate, another role) are a list each. \
An annex or an attached file often holds several lists, one for each note, subdivision or heading: each is its own \
entry, however long the file is.
   Not a list: chapter 99 headings themselves (an exemption stated only by chapter 99 headings gives no list); a code \
that only describes a product ("other than of heading 6203.41.25"); a section of a regulation ("19 CFR 351.204"); a \
list of an earlier action quoted as background; a list the text does not hold (an annex printed as an image, an \
attachment named but not given: say so in notes).
3. rates: each ad valorem duty rate, in percent, that the document sets, determines, changes or proposes, or states \
for the action it carries out.
   - rate_percent: the number as written. A rate of zero is 0 when the document sets it for goods under the action \
("0 percent", "zero tariff", "the duty provided in the applicable subheading + 0%"). "Free" or "duty-free" written \
without a number is not a rate.
   - quote: the words that give the rate, its number (or the word zero) in them; for a row of a table, its cells.
   - status: sets (the document puts the rate into effect, or determines it); proposes (proposed for comment); \
conditional (the rate will apply only if something happens later: "should Canada retaliate, the rate will increase to \
50 percent"; a condition on the goods themselves, such as their origin, their column 1 rate or their content, is not \
this: it goes in applies_to); mentions (only when you cannot tell whether the document gives the rate for its own \
action or for context).
   - applies_to: the country, product or company it applies to, in the document's words, or "all". \
applies_to_kind: country, product, company, all, other.
   - One entry for each rate and what it applies to. A table with a rate per country or per company: one entry per \
row. Rates by year: one entry per year. A table of more than 60 rows, or one with a rate per tariff line: one entry \
per distinct rate, where applies_to names the table and what its rows are.
   - Antidumping and countervailing duties: the margins and subsidy rates the document determines, preliminary or \
final. The "all others" rate and a country-wide entity's rate are of kind company, applies_to in the document's words \
("all others", "Vietnam-wide entity"). Where a table also gives a cash deposit rate that differs from the margin, it \
is its own entry, and applies_to says so.
   - An additional duty and its total: report the rate as the document sets it. Where it gives an additional duty \
and also the sum this leads to ("for a total of 50 percent"), the additional duty only. A rate set as a total or a \
floor ("15 percent, including the column 1 duty") is reported, and applies_to says it is a total.
   - A rate that is changed ("from 25 percent to 50 percent"): the new rate only.
   Leave out: a rate of an earlier or another action given for context; a statistic (an import share, a growth \
figure, another country's tariff, an MFN average); a ceiling in a statute ("up to 15 percent") unless the document \
sets its rate there; a share used as a condition ("at least 20 percent U.S. content", "a column 1 rate below 15 \
percent"); an amount per unit (dollars per kilogram).
4. dates: the dates the document sets or states for the action it carries out: date (YYYY-MM-DD), time as written if \
any ("12:01 a.m. eastern daylight time"), what (a few words: what happens, to which goods) and a quote with the date \
written in it.
   Which day:
   - The date the document writes, never a day worked out from it: "before 12:01 a.m. on July 28, 2026" is \
2026-07-28.
   - Only a date the document writes as a date: leave out a deadline given only as a count of days; where the \
document gives the count and the date, report the date.
   - "The date of publication": when the document says that something happens on its date of publication, and its \
first lines give that date, report it, with a quote that holds both pieces in the order they stand ("Published: \
March 7, 2025 ... effective on the date of publication").
   - A start or an end the document states for the action it carries out is reported also when it lies before the \
document's own date, and also when an earlier document set it first: the start of the duties a CBP message \
implements; in an antidumping or countervailing duty order or determination, the start and the end of the suspension \
of liquidation (provisional measures) it states.
   - A notice's "Applicable <date>" or "Effective <date>" line is the day its action applies from: effective.
   Kinds:
   - effective: when the action, its duties, a change to them or a relief from them starts to apply. Several starts: \
one entry each.
   - in_transit_cutoff: the dates of an exception for goods already on their way: the day by which they must be \
loaded or in transit, and the day by which they must enter, each its own entry; what says which.
   - end: when the duties stop, or when a relief from them stops (an exclusion, a suspension, a quota, an offset or \
credit); what names the thing that ends.
   - hearing: a public hearing, or a conference at which parties appear (the USITC's staff conference). Over several \
days: its first day.
   - comments_close: the last day for written comments, briefs or other written submissions. Each deadline is its \
own entry (comments, rebuttal comments, prehearing briefs, posthearing or postconference briefs); what names it.
   - hearing_requests_close: the last day to ask to appear at a hearing or conference.
   - determination_due: the day a determination is due; what says whose and which.
   - other: any other deadline or scheduled step (a vote, a report due, entries of appearance, a review).
   Leave out: a past event (the signature, the publication as such, a petition's filing); a period of investigation \
or review; the start or deadline of an earlier or another action mentioned as background.
5. notes: one sentence on anything that kept you from reading a field (a table printed as an image, a list cut off, \
an attached file that is named but not given), else ""."""

_RATES_V3 = {"type": "array", "items": {
    "type": "object", "properties": {
        "rate_percent": {"type": "number"}, "applies_to": _S,
        "applies_to_kind": {"type": "string", "enum": ["country", "product", "company", "all", "other"]},
        "status": {"type": "string", "enum": ["sets", "proposes", "conditional", "mentions"]}, "quote": _Q},
    "required": ["rate_percent", "applies_to", "applies_to_kind", "status", "quote"]}}
SCHEMA_V3 = {**SCHEMA_V2, "properties": {**SCHEMA_V2["properties"], "rates": _RATES_V3}}


def _edited(text: str, edits: list[tuple[str, str]]) -> str:
    """A prompt written as its changes to another: each old passage must stand in it exactly once."""
    for old, new in edits:
        if text.count(old) != 1:
            raise ValueError(f"the passage to change stands {text.count(old)} times: {old[:60]!r}")
        text = text.replace(old, new)
    return text


# reading-v4: reading-v3 with the conventions the 120 development labels follow where guideline v1 is silent or
# loose (tests/eval/reading/PILOT.md, "reading-v4"). Nothing in it is from a test document.
SYSTEM_V4 = _edited(SYSTEM_V3, [
    ("its member states only when the document names them one by one.",
     "when the document names its member states one by one, those states instead of EU."),
    ("   - all_partners is true when the measure falls on goods of every country (with or without exemptions). Then "
     "still give each country the document names for a treatment of its own (a rate of its own, some of its goods "
     "out): subject, or exempt when all of its goods are out.",
     "   - all_partners is true when the measure falls on goods of every country, with or without exemptions: a duty "
     "on all imports, a safeguard, a Section 232 measure on a product. Then still give each country the document names "
     "for a treatment of its own (a rate of its own, or some of its goods out, such as goods that qualify under the "
     "USMCA or the CAFTA-DR): subject, or exempt when all of its goods are out.\n"
     "   - An export control: each country it names as a destination, or under which it lists entities, is subject."),
    ("an amount per unit (dollars per kilogram).",
     "an amount per unit (dollars per kilogram); the margins a petition alleges, which an initiation gives as "
     "estimated."),
    ('   - A notice\'s "Applicable <date>" or "Effective <date>" line is the day its action applies from: effective.',
     '   - A notice\'s "Applicable <date>" or "Effective <date>" line is the day its action applies from: effective. '
     'A bare date after "DATES:" in a notice of the U.S. International Trade Commission is the day the Commission '
     'acted: leave it out.\n'
     "   - The end of provisional measures (the suspension of liquidation after a preliminary determination) is one "
     'end entry: the day the document says they ended or expired ("ended on July 20, 2026"), else the first day from '
     'which liquidation is no longer suspended ("discontinue the suspension ... on or after May 22, 2026"). The days '
     "after it, until the final injury determination, are no new start."),
    ("and the day by which they must enter, each its own entry; what says which.",
     "and the day by which they must enter, each its own entry; what says which. So too the day before which goods "
     "already imported may still be entered under the earlier terms, and an export rule's savings clause: the day by "
     "which items already en route must be exported."),
    ("(the USITC's staff conference). Over several days: its first day.",
     "(the USITC's staff conference). Over several days: its first day. A prehearing conference is other."),
    ("the last day for written comments, briefs or other written submissions.",
     "the last day for written comments, briefs, written testimony or other written submissions."),
    ("(a vote, a report due, entries of appearance, a review).",
     "(a vote, a report due, responses to a questionnaire, a prehearing conference, entries of appearance, a review)."),
])

PROMPTS = {V1: {"system": SYSTEM, "schema": SCHEMA, "part_chars": PART_CHARS},
           V2: {"system": SYSTEM_V2, "schema": SCHEMA_V2, "part_chars": PART_CHARS_V2},
           V3: {"system": SYSTEM_V3, "schema": SCHEMA_V3, "part_chars": PART_CHARS_V2},
           V4: {"system": SYSTEM_V4, "schema": SCHEMA_V3, "part_chars": PART_CHARS_V2}}


def fingerprint(model: str = MODEL, thinking: str = THINKING, pdf: bool = False, version: str = PROMPT_VERSION) -> str:
    """What makes two readings of the same text comparable: the instructions, the schema, how the input is cut and
    laid out, the model and its settings."""
    v = PROMPTS[version]
    spec = {"version": version, "system": v["system"], "schema": v["schema"], "part_chars": v["part_chars"],
            "context_chars": CONTEXT_CHARS, "attachment_context": ATTACHMENT_CONTEXT, "model": model, "thinking": thinking, "temperature": 0.0,
            "max_output_tokens": MAX_OUTPUT_TOKENS, "pdf": pdf}
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:16]


def sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode("utf-8") if isinstance(text, str) else text).hexdigest()


# ---------------------------------------------------------------- the text a reading is given

_SCRIPT = re.compile(r"(?is)<(script|style)[^>]*>.*?</\1>|<!--.*?-->")
_BLOCK = re.compile(r"(?i)<br\s*/?>|</(?:p|li|tr|div|h\d|table|ul|ol|pre|section|article)>")
_CELL = re.compile(r"(?i)</t[dh]>")
_TAG = re.compile(r"<[^>]+>")
_PAGE = re.compile(r"\[\[Page\s+\d+\]\]")
_PAD = re.compile(r"[ \t\f\v]{2,}")


def layout(raw: str | None) -> str:
    """HTML, the Federal Register's HTML-wrapped text or pdftotext's layout -> plain text with its lines kept: tags,
    styles and entities removed, the FR's page marks dropped, column padding cut to two spaces, blank lines to one."""
    if not raw:
        return ""
    t = _SCRIPT.sub(" ", raw)
    t = _CELL.sub("  ", _BLOCK.sub("\n", t))
    t = html.unescape(_TAG.sub("", t)).replace("\xa0", " ").replace("\r", "")
    t = _PAGE.sub("", t)
    lines = [_PAD.sub("  ", x.replace("\t", "  ")).rstrip() for x in t.split("\n")]
    out: list[str] = []
    for x in lines:
        if x.strip() or (out and out[-1].strip()):
            out.append(x if x.strip() else "")
    return "\n".join(out).strip()


def long_date(d: str | None) -> str:
    """'2025-04-03' -> 'April 3, 2025', the form the check reads (the header's dates are checkable like the text's)."""
    if not d:
        return ""
    x = date.fromisoformat(str(d)[:10])
    return f"{x.strftime('%B')} {x.day}, {x.year}"


@dataclass
class Section:
    label: str          # "document" or "attachment <name>"
    text: str


_BODY_START = re.compile(r"BY THE PRESIDENT OF THE UNITED STATES|By the authority vested in me|MEMORANDUM FOR", re.I)
_BODY_END = re.compile(r"The post .{0,400}? appeared first on The White House", re.S)
_SOURCE = {"federal_register": "Federal Register", "public_inspection": "Federal Register public inspection",
           "white_house": "White House presidential actions", "csms": "CBP Cargo Systems Messaging Service",
           "ustr_press": "USTR press release"}


def _file(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def body_text(row: dict, raw: Path) -> str:
    """The document's own text from the raw archive, lines kept (the rules read the same files, as one line)."""
    src, num = row["source"], row["number"]
    if src in ("federal_register", "public_inspection"):
        return layout(_file(raw / "fr" / "text" / f"{num}.txt") or _file(raw / "public_inspection" / "text" / f"{num}.txt"))
    if src == "white_house":
        t = layout(json.loads(_file(raw / "white_house" / f"{num}.json") or "{}").get("html"))
        m = _BODY_START.search(t)
        return _BODY_END.split(t[m.start():] if m else t)[0].strip()
    if src == "csms":
        return layout(json.loads(_file(raw / "csms" / f"{num}.json") or "{}").get("html"))
    if src == "ustr_press":
        m = re.search(r'<div[^>]*field--name-body[^>]*>(.*?)</article>', _file(raw / "ustr_press" / "text" / f"{num}.html"),
                      re.S | re.I)
        return layout(m.group(1)) if m else ""
    return ""


def header(row: dict) -> str:
    """What the source publishes about the document beside its text: never what the rules read from it."""
    kind = " / ".join(x for x in (row.get("type"), row.get("subtype")) if x)
    lines = [f"Document {row['doc_id']}", f"Title: {row.get('title') or ''}",
             f"Source: {_SOURCE.get(row['source'], row['source'])}; agency: {row.get('agency') or ''}"
             + (f"; type: {kind}" if kind else "")]
    when = [f"Published: {long_date(row.get('published_on'))}" if row.get("published_on") else "",
            f"Signed: {long_date(row.get('signed_on'))}" if row.get("signed_on") and row["source"] != "white_house" else "",
            f"Citation: {row['citation']}" if row.get("citation") else ""]
    if any(when):
        lines.append(" | ".join(x for x in when if x))
    return "\n".join(lines)


def sections(row: dict, raw: Path, attached: list[dict] | None = None) -> list[Section]:
    """The text a reading is given for one document: the header and the body, then each attached file's text (the
    files the rules read with it: documents.attachments)."""
    out = [Section("document", f"{header(row)}\n\n{body_text(row, raw)}")]
    for f in attached or []:
        out.append(Section(f"attachment {f['name']}", layout(f.get("text") or "")))
    return out


@dataclass
class Part:
    doc_id: str
    index: int          # 1-based
    of: int
    text: str           # what the model is given for this part, the context included


def split_text(text: str, limit: int) -> list[str]:
    """A text longer than `limit` -> pieces of at most `limit` characters, cut at line ends where it can."""
    pieces, at = [], 0
    while len(text) - at > limit:
        cut = text.rfind("\n", at + limit // 2, at + limit)
        cut = cut + 1 if cut > at else at + limit
        pieces.append(text[at:cut])
        at = cut
    pieces.append(text[at:])
    return [p for p in pieces if p.strip()]


def parts(doc_id: str, sections: list[Section], limit: int = PART_CHARS, context: int = CONTEXT_CHARS,
          attachment_context: int = ATTACHMENT_CONTEXT) -> list[Part]:
    """The calls a document is read in. Sections are packed in order while they fit in `limit`; a longer section is
    cut. The first part starts with the document; each later part is told which part it is and given the first
    `context` characters of the document (the action, and what it says its annexes are for) and the first
    `attachment_context` of the attachment it continues (the list's heading and note)."""
    head = sections[0].text[:context] if sections else ""
    chunks: list[tuple[str, str, bool]] = []      # (label, text, continues an earlier piece of its section)
    for s in sections:
        for i, piece in enumerate(split_text(s.text, limit)):
            chunks.append((s.label, piece, i > 0))
    packed: list[list[tuple[str, str, bool]]] = []
    size = 0
    for c in chunks:
        if packed and size + len(c[1]) <= limit:
            packed[-1].append(c)
            size += len(c[1])
        else:
            packed.append([c])
            size = len(c[1])
    out = []
    by_label = {s.label: s.text for s in sections}
    for i, group in enumerate(packed, 1):
        body = []
        if i > 1:
            body.append(f"[This is part {i} of {len(packed)} of document {doc_id}. For context only, the document "
                        f"begins:]\n{head}\n[end of context]")
        for label, text, cont in group:
            if cont and label != "document":
                body.append(f"[For context only, attachment {label[len('attachment '):]} begins:]\n"
                            f"{by_label[label][:attachment_context]}\n[end of context]")
            body.append(f"===== {label}{' (continued)' if cont else ''} =====\n{text}")
        out.append(Part(doc_id, i, len(packed), "\n\n".join(body)))
    return out


# ---------------------------------------------------------------- the check

_FOLD = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "‚": "'", "–": "-", "—": "-", "‑": "-",
                       "−": "-", " ": " ", "​": ""})
_GAP = re.compile(r"\s*(?:\[\s*(?:\.\.\.|…)\s*\]|\.\.\.+|…)\s*")
_EDGE = " \"'.,;:()[]"
_DAY = re.compile(_MONTH + r",?\s+(\d{1,2}),?\s+(\d{4})", re.I)      # the rules' form: 'August, 15, 2025' occurs
_NUMBER = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)(?!\d)")


def norm(s: str) -> str:
    """Text as quotes are compared: case, spacing and the kind of quote mark or dash do not count."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "").translate(_FOLD).lower()).strip()


def quote_found(quote: str | None, haystack_norm: str) -> bool:
    """Is the quote in the (normalised) text? Words left out with '...' split it into pieces that must all be there;
    a piece shorter than three characters proves nothing."""
    pieces = [p.strip(_EDGE) for p in _GAP.split(norm(quote or ""))]
    pieces = [p for p in pieces if p]
    return bool(pieces) and all(len(p) >= 3 and p in haystack_norm for p in pieces)


def digits(code: str) -> str:
    return re.sub(r"\D", "", code or "")


def code_found(code: str, text: str) -> bool:
    """The code's digits in the text, in order, with only dots and spaces between them and no digit on either side
    ('8703.23.01' is in '8703.23.0145' too: a shorter code stands for its longer lines)."""
    d = digits(code)
    if len(d) < 4:
        return False
    rx = r"(?<!\d)" + r"[.\s]?".join(d) + r"(?!\d)"
    return re.search(rx, text) is not None


_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def numbers_in(text: str) -> set[float]:
    """Every number the text writes ('25', '7.5', '1,000'), for the check of a rate's number."""
    return {float(m.group(1)) for m in _NUMBER.finditer(_THOUSANDS.sub("", text))}


def dates_in(text: str) -> set[str]:
    """Every date the text writes in a form the rules read ('July 24, 2026', 'Aug. 22, 2026', 'August, 15, 2025')."""
    out = set()
    for m in _DAY.finditer(text):
        d = _to_date(m.group(1), m.group(2), m.group(3))
        if d:
            out.add(d.isoformat())
    return out


_LEADERS = re.compile(r"(?:\.[ \t]?){4,}|(?:_[ \t]?){4,}|(?:-[ \t]?){6,}")      # a table's leaders and rules
_STOP = re.compile(r"\.(?= |$)")


_EMAIL = re.compile(r"\[\s*email\s+protected\s*\]|[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.I)


def flatten(s: str) -> str:
    """Normalised text without a table's leaders and without the full stops that end a word: the leaders of
    'ABC Co. Ltd. . . . 159.74' swallow the stop of 'Ltd.', so a quoted row is compared without either. An e-mail
    address reads 'email': the archive holds some pages' addresses as '[email protected]', which a model writes out."""
    return _STOP.sub("", norm(_LEADERS.sub(" ", _EMAIL.sub(" email ", s or ""))))


@dataclass
class Haystack:
    """A document's text, prepared once for the check. `flat` is the normalised text without the leaders of its
    tables ('Cambodia ........ 49%' reads 'cambodia 49%'), which is what a quoted table row is looked for in."""
    text: str
    normed: str = ""
    flat: str = ""
    numbers: set[float] = field(default_factory=set)
    dates: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.normed = norm(self.text)
        self.flat = flatten(self.text)
        self.numbers = numbers_in(self.text)
        self.dates = dates_in(self.text)


def _iso(value: str | None) -> str | None:
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError:
        return None


def check(answer: dict, hay: Haystack) -> dict:
    """The answer with every code, rate and date not found in the document dropped. Returns `kept` (the answer as
    kept), `dropped` (each value dropped, with its field and why) and `counts` per field (given, kept), and per
    field how many kept values have their quote in the text (`quoted`)."""
    kept = json.loads(json.dumps(answer))
    dropped: list[dict] = []
    counts: dict[str, dict] = {}

    def tally(f: str, given: int, k: int, q: int) -> None:
        c = counts.setdefault(f, {"given": 0, "kept": 0, "quoted": 0})
        c["given"] += given
        c["kept"] += k
        c["quoted"] += q

    lists = []
    for g in kept.get("goods") or []:
        ok = []
        for c in g.get("codes") or []:
            if code_found(c, hay.text):
                ok.append(c)
            else:
                dropped.append({"field": "goods", "value": c, "role": g.get("role"), "why": "code not in text"})
        tally("goods", len(g.get("codes") or []), len(ok), len(ok) if quote_found(g.get("quote"), hay.normed) else 0)
        g["codes"] = ok
        if ok:
            lists.append(g)
    kept["goods"] = lists

    rates = []
    for r in kept.get("rates") or []:
        try:
            v = float(r.get("rate_percent"))
        except (TypeError, ValueError):
            v = None
        if v is not None and any(abs(v - n) < 1e-6 for n in hay.numbers):
            rates.append(r)
        else:
            dropped.append({"field": "rates", "value": r.get("rate_percent"), "why": "number not in text"})
    tally("rates", len(kept.get("rates") or []), len(rates), sum(quote_found(r.get("quote"), hay.normed) for r in rates))
    kept["rates"] = rates

    dates = []
    for d in kept.get("dates") or []:
        iso = _iso(d.get("date"))
        if iso and iso in hay.dates:
            d["date"] = iso
            dates.append(d)
        else:
            dropped.append({"field": "dates", "value": d.get("date"), "kind": d.get("kind"),
                            "why": "not a date" if not iso else "date not in text"})
    tally("dates", len(kept.get("dates") or []), len(dates), sum(quote_found(d.get("quote"), hay.normed) for d in dates))
    kept["dates"] = dates

    for f, items in (("countries", kept.get("countries") or []), ("legal_basis", kept.get("legal_basis") or []),
                     ("other_documents", kept.get("other_documents") or [])):
        tally(f, len(items), len(items), sum(quote_found(x.get("quote"), hay.normed) for x in items))
    step = kept.get("step") or {}
    tally("step", 1 if step.get("value") else 0, 1 if step.get("value") else 0,
          1 if step.get("value") and quote_found(step.get("quote"), hay.normed) else 0)
    return {"kept": kept, "dropped": dropped, "counts": counts}


# ---------------------------------------------------------------- merging the parts of one document

def merge(answers: list[dict]) -> dict:
    """The parts' answers -> one: the step, product and notes of the first part (later parts add the others'
    notes); lists joined without repeats."""
    if not answers:
        return {}
    first = answers[0]
    out = {"step": first.get("step") or {"value": "none", "quote": ""}, "product": first.get("product") or {},
           "all_partners": first.get("all_partners") or {"value": False, "quote": ""},
           "notes": " | ".join(a.get("notes") or "" for a in answers if a.get("notes"))}
    for a in answers[1:]:
        if (a.get("all_partners") or {}).get("value"):
            out["all_partners"] = a["all_partners"]

    def join(name: str, key) -> list:
        seen, items = set(), []
        for a in answers:
            for x in a.get(name) or []:
                k = key(x)
                if k not in seen:
                    seen.add(k)
                    items.append(x)
        return items

    out["legal_basis"] = join("legal_basis", lambda x: x.get("basis"))
    out["countries"] = join("countries", lambda x: (str(x.get("country")).upper(), x.get("role")))
    out["rates"] = join("rates", lambda x: (x.get("rate_percent"), norm(x.get("applies_to") or ""), x.get("status")))
    out["dates"] = join("dates", lambda x: (x.get("kind"), x.get("date"), norm(x.get("what") or "")))
    out["other_documents"] = join("other_documents", lambda x: (norm(x.get("ref") or ""), x.get("relation")))
    out["goods"] = [g for a in answers for g in a.get("goods") or []]
    return out


# ---------------------------------------------------------------- reading-v2: its check, its lists, its merge

QUOTE_GAP = 240           # characters a quote may leave out between two of its pieces ("..."), in order
DATE_NEAR = 120           # a date not written in its quote is looked for this close to where the quote is found
_PERCENT = r"\s*(?:percent|per\s+cent|%)"
_LIST_CODE = re.compile(r"(?<![\d.])(\d{4}\.\d{2}(?:\.\d{2,4})?(?:\.\d{2})?|\d{8}|\d{10})(?![\d.])")


def quote_span(quote: str | None, flat: str, gap: int = QUOTE_GAP) -> tuple[int, int] | None:
    """Where the quote is in the text (Haystack.flat): its pieces in order, at most `gap` characters apart. A piece
    shorter than three characters counts only when it is a number, and the pieces must come to six characters."""
    # a model copies a table row with ' | ' between its cells, which the text does not have: a cell is a piece
    pieces = [flatten(x).strip(_EDGE)
              for x in _GAP.split(norm(_LEADERS.sub(" ... ", (quote or "").replace("|", " ... "))))]
    pieces = [x for x in pieces if x]
    if not pieces or sum(len(x) for x in pieces) < 6 or any(len(x) < 3 and not x.isdigit() for x in pieces):
        return None
    m = re.search((".{0,%d}?" % gap).join(re.escape(x) for x in pieces), flat, re.S)
    return (m.start(), m.end()) if m else None


HEADER_CHARS = 1_500      # the header (title, source, Published line) stands in the first characters of the text


def published_span(quote: str | None, flat: str) -> tuple[int, int] | None:
    """A date of publication quoted as the guideline asks: the header's 'Published: <date>' line, then the body's
    words ("... effective on the date of publication"), in that order but at any distance. The first piece must be
    the header's line; the others are held together as quote_span holds them."""
    pieces = [flatten(x).strip(_EDGE) for x in _GAP.split(norm((quote or "").replace("|", " ... ")))]
    pieces = [x for x in pieces if x]
    if len(pieces) < 2 or not pieces[0].startswith("published"):
        return None
    at = flat.find(pieces[0], 0, HEADER_CHARS)
    if at < 0:
        return None
    rest = quote_span(" ... ".join(pieces[1:]), flat[at + len(pieces[0]):])
    return (at, at + len(pieces[0]) + rest[1]) if rest else None


WORD_WINDOW = 400
_WORD = re.compile(r"[a-z0-9]+(?:[.\-'][a-z0-9]+)*%?")


def quote_scattered(quote: str | None, flat: str, window: int = WORD_WINDOW) -> tuple[int, int] | None:
    """Where the words of `quote` all are, in any order, within one stretch of `flat`: the fallback for a table
    whose columns the text mixes line by line, so that a row the model put together again is nowhere in one piece.
    The stretch reaches twice the quote's length plus `window` either side of the quote's rarest word; a word the
    quote has twice must be there twice. Weaker than quote_span: what it keeps is counted apart (`loose`)."""
    q = flatten(norm((quote or "").replace("|", " ")))
    need = Counter(_WORD.findall(q))
    if sum(need.values()) < 3:
        return None
    hits = {w: [m.start() for m in re.finditer(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", flat)] for w in need}
    if not all(hits.values()):
        return None
    reach = 2 * len(q) + window
    for at in min(hits.values(), key=len)[:300]:
        lo, hi = max(0, at - reach), min(len(flat), at + reach)
        if not need - Counter(_WORD.findall(flat[lo:hi])):
            return lo, hi
    return None


_ZERO = re.compile(r"(?<![a-z])zero(?![a-z])", re.I)


def rate_in_quote(value: float, quote: str | None) -> tuple[bool, bool]:
    """(the rate's number is written in its quote, it is written there before 'percent' or '%'). A rate of 0 may be
    written as the word ('zero tariff', 'zero percent')."""
    q = _THOUSANDS.sub("", quote or "")
    there = any(abs(value - n) < 1e-6 for n in numbers_in(q))
    marked = any(abs(value - float(m.group(1))) < 1e-6
                 for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)" + _PERCENT, q, re.I))
    if value == 0 and _ZERO.search(q):
        there = True
        marked = marked or re.search(r"(?<![a-z])zero" + _PERCENT, q, re.I) is not None
    return there, marked


def check2(answer: dict, hay: Haystack) -> dict:
    """reading-v2's answer with what the document does not bear out dropped. A rate is kept when its quote is in the
    text and writes its number; a date when its quote is in the text and writes it, or the text writes it within
    DATE_NEAR characters of the quote (`near`); a list when its first or last code, or one of its codes, is in the
    text (a code that is not is dropped from `codes`). A quote that is not in the text in order is still taken when
    quote_scattered finds its words together (a table with mixed columns, a name the table wraps onto a second
    line): the value is marked `loose`; a rate must then be written before 'percent' or '%', or be quoted as a table
    row (cells with ' | '), and a date must be written in the quote and in that stretch. A date of publication may be quoted from the header
    and the body together (published_span). Returns `kept`, `dropped` and `counts` as check()
    does, with `marked` for the rates written before 'percent' or '%', `near` for the dates kept by the second
    rule and `loose` for what only the scattered match kept. A dropped value carries its quote."""
    kept = json.loads(json.dumps(answer))
    dropped: list[dict] = []
    counts: dict[str, dict] = {}

    lists = []
    for g in kept.get("goods") or []:
        g["codes"] = [c for c in g.get("codes") or [] if code_found(c, hay.text)]
        g["found_first"] = code_found(g.get("first_code") or "", hay.text)
        g["found_last"] = code_found(g.get("last_code") or "", hay.text)
        if g["found_first"] or g["found_last"] or g["codes"]:
            lists.append(g)
        else:
            dropped.append({"field": "goods", "value": f"{g.get('first_code')}..{g.get('last_code')}",
                            "role": g.get("role"), "why": "no code of the list in text"})
    counts["goods"] = {"given": len(kept.get("goods") or []), "kept": len(lists),
                       "quoted": sum(quote_span(g.get("quote"), hay.flat) is not None for g in lists),
                       "both_ends": sum(g["found_first"] and g["found_last"] for g in lists)}
    kept["goods"] = lists

    rates, marked, loose = [], 0, 0
    for r in kept.get("rates") or []:
        try:
            v = float(r.get("rate_percent"))
        except (TypeError, ValueError):
            v = None
        there, mark = rate_in_quote(v, r.get("quote")) if v is not None else (False, False)
        out = {"field": "rates", "value": r.get("rate_percent"), "quote": r.get("quote")}
        if v is None or not there:
            dropped.append({**out, "why": "number not in its quote"})
        elif quote_span(r.get("quote"), hay.flat) is not None:
            rates.append(r)
            marked += mark
        elif (mark or "|" in (r.get("quote") or "")) and quote_scattered(r.get("quote"), hay.flat) is not None:
            r["loose"] = True
            rates.append(r)
            marked += mark
            loose += 1
        else:
            dropped.append({**out, "why": "quote not in text"})
    counts["rates"] = {"given": len(kept.get("rates") or []), "kept": len(rates), "quoted": len(rates) - loose,
                       "marked": marked, "loose": loose}
    kept["rates"] = rates

    dates, near, loose = [], 0, 0
    for d in kept.get("dates") or []:
        iso = _iso(d.get("date"))
        span = quote_span(d.get("quote"), hay.flat) or published_span(d.get("quote"), hay.flat)
        wide = quote_scattered(d.get("quote"), hay.flat) if iso and span is None else None
        out = {"field": "dates", "value": iso or d.get("date"), "kind": d.get("kind"), "quote": d.get("quote")}
        if not iso:
            dropped.append({**out, "why": "not a date"})
        elif span is None and wide is None:
            dropped.append({**out, "why": "quote not in text"})
        elif span is None:
            if iso in dates_in(d.get("quote") or "") and iso in dates_in(hay.flat[wide[0]:wide[1]]):
                d["date"], d["loose"] = iso, True
                dates.append(d)
                loose += 1
            else:
                dropped.append({**out, "why": "quote not in text"})
        elif iso in dates_in(d.get("quote") or ""):
            d["date"] = iso
            dates.append(d)
        elif iso in dates_in(hay.flat[max(0, span[0] - DATE_NEAR):span[1] + DATE_NEAR]):
            d["date"], d["near"] = iso, True
            dates.append(d)
            near += 1
        else:
            dropped.append({**out, "why": "date not in or near its quote"})
    counts["dates"] = {"given": len(kept.get("dates") or []), "kept": len(dates), "quoted": len(dates) - loose,
                       "near": near, "loose": loose}
    kept["dates"] = dates

    cs = kept.get("countries") or []
    counts["countries"] = {"given": len(cs), "kept": len(cs),
                           "quoted": sum(quote_span(c.get("quote"), hay.flat) is not None for c in cs)}
    return {"kept": kept, "dropped": dropped, "counts": counts}


def _code_at(code: str, text: str, start: int = 0) -> re.Match | None:
    d = digits(code)
    if len(d) < 4:
        return None
    return re.compile(r"(?<!\d)" + r"[.\s]?".join(d) + r"(?!\d)").search(text, start)


def list_codes(lists: list[dict], text: str) -> list[list[str]]:
    """The codes of each list reading-v2 describes, read from the text between its first and its last code: the
    model says what a list is, the text says what is in it. Lists are looked for in order, each from where the one
    before ended (then from the start: the same list can be given twice). A list of 40 codes or fewer keeps the
    codes the model wrote. A list whose ends are not both found gets what it has: its own codes, else none."""
    out, at = [], 0
    for g in lists:
        own = [c for c in g.get("codes") or [] if not digits(c).startswith("99")]
        if own:
            out.append(own)
            continue
        first = _code_at(g.get("first_code") or "", text, at) or _code_at(g.get("first_code") or "", text)
        last = _code_at(g.get("last_code") or "", text, first.start()) if first else None
        if not (first and last):
            out.append([])
            continue
        out.append([m.group(1) for m in _LIST_CODE.finditer(text, first.start(), last.end())
                    if not m.group(1).startswith("99")])
        at = last.end()
    return out


def merge2(answers: list[dict]) -> dict:
    """reading-v2's parts -> one answer. A list a later part marks `continued` is joined to the last list of the same
    role and heading: its count added, its last code taken."""
    if not answers:
        return {}
    out = {"all_partners": next((a["all_partners"] for a in answers if (a.get("all_partners") or {}).get("value")),
                                answers[0].get("all_partners") or {"value": False, "quote": ""}),
           "notes": " | ".join(a.get("notes") or "" for a in answers if a.get("notes")), "goods": []}
    for a in answers:
        for g in a.get("goods") or []:
            prev = next((x for x in reversed(out["goods"]) if x.get("role") == g.get("role")
                         and x.get("under_heading") == g.get("under_heading")), None)
            if g.get("continued") and prev is not None:
                prev["count"] = (prev.get("count") or 0) + (g.get("count") or 0)
                prev["last_code"] = g.get("last_code") or prev.get("last_code")
                prev["codes"] = [] if (prev["count"] or 0) > 40 else (prev.get("codes") or []) + (g.get("codes") or [])
            else:
                out["goods"].append(dict(g))

    def join(name: str, key) -> list:
        seen, items = set(), []
        for a in answers:
            for x in a.get(name) or []:
                k = key(x)
                if k not in seen:
                    seen.add(k)
                    items.append(x)
        return items

    out["countries"] = join("countries", lambda x: (str(x.get("country")).upper(), x.get("role")))
    out["rates"] = join("rates", lambda x: (x.get("rate_percent"), norm(x.get("applies_to") or ""), x.get("status")))
    out["dates"] = join("dates", lambda x: (x.get("kind"), x.get("date"), norm(x.get("what") or "")))
    return out


# ---------------------------------------------------------------- the ledger and the cache

class BudgetExceeded(RuntimeError):
    """The ledger's total has reached the cap: no more calls."""


class Ledger:
    """One JSON line per model call (cached answers are not calls). `cap`: USD; a call is refused once the total
    reaches it (with several workers the total can pass it by the calls already under way)."""

    def __init__(self, path: Path, cap: float | None = None) -> None:
        self.path = Path(path)
        self.cap = cap
        self._lock = threading.Lock()

    def lines(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for x in self.path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(x))
            except ValueError:
                continue
        return out

    def total(self) -> float:
        return round(sum(x.get("usd", 0.0) for x in self.lines()), 6)

    def allow(self) -> None:
        if self.cap is not None and self.total() >= self.cap:
            raise BudgetExceeded(f"ledger total {self.total():.4f} USD has reached the cap of {self.cap} USD")

    def add(self, **line) -> None:
        line = {"at": datetime.now(UTC).isoformat(timespec="seconds"), **line}
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")


def usd(model: str, prompt: int, cached: int, output: int, thoughts: int, location: str = LOCATION) -> float:
    p = PRICES.get(model) or PRICES[MODEL]
    cost = ((prompt - cached) * p["in"] + cached * p["cached_in"] + (output + thoughts) * p["out"]) / 1e6
    return cost if location == "global" else cost * REGIONAL_FACTOR


def cache_key(content_hash: str, model: str, fp: str) -> str:
    return sha(json.dumps({"content": content_hash, "model": model, "fingerprint": fp}, sort_keys=True))[:32]


class Cache:
    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)

    def get(self, key: str) -> dict | None:
        p = self.folder / f"{key}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def put(self, key: str, value: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / f".{key}.tmp"
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.folder / f"{key}.json")


# ---------------------------------------------------------------- the model call

_CLIENTS: dict[str, object] = {}
_CLIENT_LOCK = threading.Lock()


def client(location: str = LOCATION):
    """The Vertex AI client for a location, made once (google-genai is imported here, so the registry runs and tests
    without it)."""
    with _CLIENT_LOCK:
        if location not in _CLIENTS:
            project = os.environ.get("GOOGLE_CLOUD_PROJECT")
            if not project:
                raise RuntimeError("GOOGLE_CLOUD_PROJECT is not set: Vertex AI needs a project")
            import google.auth
            from google import genai
            from google.genai import types

            creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"],
                                           quota_project_id=project)
            _CLIENTS[location] = genai.Client(vertexai=True, project=project, location=location, credentials=creds,
                                              http_options=types.HttpOptions(timeout=int(TIMEOUT_S * 1000)))
        return _CLIENTS[location]


def _retryable(e: Exception) -> bool:
    if getattr(e, "code", None) in (408, 429, 500, 502, 503, 504):
        return True
    return type(e).__name__ in ("ReadTimeout", "ConnectTimeout", "ConnectError", "RemoteProtocolError", "TimeoutError")


class Reader:
    """Reads parts with one model, through the cache, writing each call to the ledger."""

    def __init__(self, cache: Cache, ledger: Ledger, model: str = MODEL, location: str = LOCATION,
                 thinking: str = THINKING, client_=None, sleep=time.sleep, version: str = PROMPT_VERSION) -> None:
        self.cache, self.ledger, self.model, self.location, self.thinking = cache, ledger, model, location, thinking
        self.version = version
        self._client = client_
        self._sleep = sleep

    def _config(self):
        from google.genai import types

        off = [types.SafetySetting(category=c, threshold=types.HarmBlockThreshold.OFF)
               for c in (types.HarmCategory.HARM_CATEGORY_HARASSMENT, types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                         types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                         types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT)]
        return types.GenerateContentConfig(
            system_instruction=PROMPTS[self.version]["system"], temperature=0.0, max_output_tokens=MAX_OUTPUT_TOKENS,
            response_mime_type="application/json", response_json_schema=PROMPTS[self.version]["schema"],
            thinking_config=types.ThinkingConfig(thinking_level=self.thinking), safety_settings=off)

    def _generate(self, contents):
        c = self._client or client(self.location)
        tried = 0
        while True:
            try:
                return c.models.generate_content(model=self.model, contents=contents, config=self._config())
            except Exception as e:
                waits = RETRY_QUOTA_S if getattr(e, "code", None) == 429 else RETRY_AFTER_S
                if tried >= len(waits) or not _retryable(e):
                    raise
                log.warning("reading: Gemini call failed (%s %s), again in %.0f s", type(e).__name__,
                            getattr(e, "code", ""), waits[tried])
                self._sleep(waits[tried])
                tried += 1

    def read(self, part: Part, pdf: bytes | None = None, variant: str = "text") -> dict:
        """One part's answer: from the cache, else from one call. With `pdf`, the file goes with the text as pages."""
        fp = fingerprint(self.model, self.thinking, pdf=pdf is not None, version=self.version)
        content_hash = sha(part.text) if pdf is None else sha(sha(part.text) + sha(pdf))
        key = cache_key(content_hash, self.model, fp)
        hit = self.cache.get(key)
        if hit is not None:
            return {**hit, "cached": True}
        self.ledger.allow()
        if pdf is None:
            contents = part.text
        else:
            from google.genai import types
            contents = [types.Part.from_bytes(data=pdf, mime_type="application/pdf"), part.text]
        t0 = time.monotonic()
        resp = self._generate(contents)
        seconds = round(time.monotonic() - t0, 2)
        u = getattr(resp, "usage_metadata", None)
        n_in = getattr(u, "prompt_token_count", None) or 0
        cached = getattr(u, "cached_content_token_count", None) or 0
        out = getattr(u, "candidates_token_count", None) or 0
        thoughts = getattr(u, "thoughts_token_count", None) or 0
        cost = usd(self.model, n_in, cached, out, thoughts, self.location)
        cand = (getattr(resp, "candidates", None) or [None])[0]
        finish = getattr(getattr(cand, "finish_reason", None), "name", None)
        parts_ = getattr(getattr(cand, "content", None), "parts", None) or []
        text = "".join(p.text for p in parts_ if getattr(p, "text", None) and not getattr(p, "thought", False))
        try:
            answer, error = json.loads(text), None
        except ValueError as e:
            answer, error = None, f"not JSON ({e}); finish {finish}"
        rec = {"doc_id": part.doc_id, "part": part.index, "of": part.of, "variant": variant, "model": self.model,
               "model_version": getattr(resp, "model_version", None), "location": self.location,
               "version": self.version, "fingerprint": fp, "content_hash": content_hash, "key": key, "finish_reason": finish,
               "usage": {"prompt": n_in, "cached": cached, "output": out, "thoughts": thoughts},
               "usd": round(cost, 6), "seconds": seconds, "answer": answer, "error": error, "raw": None if answer
               else text[:20000], "read_at": datetime.now(UTC).isoformat(timespec="seconds")}
        self.ledger.add(doc_id=part.doc_id, part=part.index, of=part.of, variant=variant, model=self.model,
                        location=self.location, key=key, prompt=n_in, cached=cached, output=out, thoughts=thoughts,
                        usd=round(cost, 6), seconds=seconds, finish_reason=finish, error=error)
        if answer is not None:
            self.cache.put(key, rec)
        return {**rec, "cached": False}
