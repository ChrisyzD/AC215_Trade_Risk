# Labelling an official document: the guideline

Version v1, 2026-12-09. Frozen for the labelling round of
[PLAN_READING.md](../../../../../docs/official-verification/PLAN_READING.md) ("Labels"): it is not changed while the
round runs. Where it is unclear or does not fit a document, give your best reading and say so in `unsure`.

You label one official United States trade document: a Federal Register notice, a presidential proclamation, order
or memorandum, a CBP message to importers or a USTR release, with the files attached to it. Your label is the
reference that a model's reading and a program's rules are scored against. It must say what the document states, no
more and no less.

## Rules for every field

- **Only this document.** Label what the document itself states or does. Use no outside knowledge, and take nothing
  from an earlier or another action that the document only mentions as background.
- **A document that carries out an earlier action** (a CBP message, an implementing notice, an amendment) is
  labelled for what it states about that action: the rates, dates, countries and lists it gives for the action it
  carries out are labelled as if it set them.
- **Every value has a quote**: words copied exactly from the document, as few as show the value (at most 30 words).
  Write `...` where you leave words out. A value you cannot quote is not labelled.
  - For a row of a table, copy the row's cells in reading order with ` | ` between them.
  - Where the file has mixed the columns of a table, so that a row's words are not together, quote the pieces you
    can find, each copied exactly, with `...` between them.
- **Said twice, labelled once.** A rate, date or list that the document gives in two places (the body and an annex,
  a summary and the formal text) is one value. Quote the formal place: the operative text, or the annex that changes
  the tariff schedule.
- **Read all of it**, the attached files too. They follow the document's own text, each under a line
  `===== attachment <name> =====`. The first lines (title, source, dates, citation) are what the publisher says about
  the document; they are part of it.
- **Unsure?** Give your best reading and add a line to `unsure` saying what the doubt is. Do not leave a value out
  because it is hard.
- **Tools.** You may run shell tools on the document file (grep, wc, a short script) to find and count things. Open
  no other file.

Not labelled: what step the document is, its legal basis, and the documents it cites. A document may have nothing to
label in a field, or in all of them.

## 1. Countries

- `countries`: each country whose goods the document's action is on (`subject`), or that the document takes out of
  it (`exempt`). The action can be a duty, or an investigation or proposal that may lead to one: the countries under
  investigation are `subject`.
- A country is `exempt` only when all of its goods are out of the measure, for now or for good ("shall not apply to
  products of Canada"). When only some of its goods are out (goods that qualify under the USMCA, goods under
  another order), the country stays `subject`.
- Write an ISO 3166-1 alpha-2 code. `EU` for the European Union; list member states only when the document names
  them one by one. Hong Kong (`HK`) and Macau (`MO`) are listed when the document names them.
- When an annex gives a row per country, list every one.
- Not listed: the United States (US-origin goods and US content are conditions, not countries); a country named
  only as background (it retaliated, it is negotiating, an earlier action concerned it).
- `all_partners`: true when the measure falls on goods of every country (with or without exemptions).

## 2. Goods lists

A list is a set of tariff classification codes (HTS headings, subheadings or statistical lines: 4 to 10 digits) that
the document gives together for one purpose: an annex, a paragraph of a note, an attached file, the scope of an
antidumping or countervailing duty case. **Do not copy long lists out.**

For each list:

- `role`, by what holds for the goods once this document applies:
  - `covered`: the action applies to them, at whatever rate, a rate of zero included. Codes inserted or added; the
    scope of an antidumping or countervailing duty case; codes the document takes off an exemption list, which so
    become subject to the duties; goods the document keeps under the action at a zero rate ("subject to the section
    232 zero tariff"). The zero is also a rate (section 3).
  - `exempt`: the action does not apply to them at all, although it otherwise would. An exclusion, an exception, a
    list "not covered by this proclamation", goods "excluded from the scope".
  - `removed`: codes the document takes off the measure's coverage: deleted from a list of covered goods, "no longer
    subject".
- `under_heading`: the chapter 99 heading the list sits under ("9903.03.14"), else "". A range of headings is
  written as the document writes it ("9903.01.43-9903.01.75").
- `where`: where the list is ("Annex II", "section 3(b)", "attachment <name>", "scope").
- `what`: the quote that says what the list does.
- `count`: how many codes it has; `count_exact` false when you estimated.
- `first_code`, `last_code`: the first and the last code of the list as they stand in the file, read from top to
  bottom, as written. Where the file prints row by row a table that ran down its columns, the codes do not ascend:
  still take the first and the last in the file.
- `codes`: all of them, as written, when the list has 40 codes or fewer; else `[]`.

One list for one purpose:

- The same codes given more than once for the same treatment (a formal list and an informational copy of it; the
  same list repeated by several notes that do the same thing) are one list. Label it at the formal place.
- The same codes given under different treatments (another heading, another rate, another role) are a list each.

Not a list:

- chapter 99 headings themselves (they go in `under_heading`); an exemption the document states only by chapter 99
  headings gives no list;
- a code that only describes a product ("other than of heading 6203.41.25");
- a section of a regulation ("19 CFR 351.204");
- a list of an earlier action quoted as background;
- a list the file does not hold (an annex printed as an image, an attachment named but not there): say so in
  `notes`.

## 3. Rates

Each ad valorem duty rate, in percent, that the document sets, determines, changes or proposes, or states for the
action it carries out.

- `rate_percent`: the number as written.
  - A rate of zero is labelled as 0 when the document sets it for goods under the action ("0 percent", "zero
    tariff", "the duty provided in the applicable subheading + 0%").
  - "Free" or "duty-free" written without a number is not labelled.
- `status`:
  - `sets`: the document puts the rate into effect, or determines it.
  - `proposes`: the rate is proposed for comment.
  - `conditional`: the rate will apply only if something happens later ("should Canada retaliate, the rate will
    increase to 50 percent"). A condition on the goods themselves (their origin, their column 1 rate, their content)
    is not this: it belongs in `applies_to`.
- `applies_to`: the country, product or company it applies to, in the document's words, or "all".
  `applies_to_kind`: `country`, `product`, `company`, `all` or `other`.
- **One entry for each rate and what it applies to.**
  - A table with a rate per country or per company: one entry per row.
  - Rates by year: one entry per year.
  - A table of more than 60 rows, or one with a rate per tariff line: one entry per distinct rate, where
    `applies_to` names the table and what its rows are and `rows` is their number.
- **Antidumping and countervailing duties:** the margins and subsidy rates the document determines, preliminary or
  final.
  - The "all others" rate and a country-wide entity's rate are entries of kind `company`, with `applies_to` in the
    document's words ("all others", "Vietnam-wide entity").
  - Where a table also gives a cash deposit rate that differs from the margin, it is its own entry, and
    `applies_to` says so.
- **An additional duty and its total.** Label the rate as the document sets it. Where it gives an additional duty
  and also the sum this leads to ("for a total of 50 percent"), label the additional duty only. A rate set as a
  total or a floor ("15 percent, including the column 1 duty") is labelled, and `applies_to` says it is a total.
- When a rate is changed ("from 25 percent to 50 percent"), label the new rate only.

Not a rate to label:

- a rate of an earlier or another action given for context;
- a statistic (an import share, a growth figure, another country's tariff, an MFN average);
- a ceiling in a statute ("up to 15 percent") unless the document sets its rate there;
- a share used as a condition ("at least 20 percent U.S. content", "a column 1 rate below 15 percent");
- an amount per unit (dollars per kilogram).

## 4. Dates

The dates the document sets or states for the action it carries out. Each has `date` (YYYY-MM-DD), `kind`, `what` (a
few words: what happens, to which goods) and a quote.

**Which day.**

- Write the date the document writes, never a day worked out from it: "before 12:01 a.m. on July 28, 2026" is
  2026-07-28.
- Label a date only when the document writes it as a date. A deadline given only as a count ("140 days after
  initiation") is not labelled; where the document gives the count and the date, label the date.
- "The date of publication": when the document says that something happens on its date of publication, and its
  first lines give that date, label the date. The quote holds both pieces, in the order they stand in the document
  ("Published: March 7, 2025 ... effective on the date of publication").
- A start the document sets is labelled also when it lies before the document's own date.

**Kinds.**

- `effective`: when the action, its duties, a change to them or a relief from them starts to apply. Several starts:
  one entry each.
- `in_transit_cutoff`: the dates of an exception for goods already on their way: the day by which they must be
  loaded or in transit, and the day by which they must enter, each its own entry. `what` says which.
- `end`: when the duties stop, or when a relief from them stops (an exclusion, a suspension, a quota, an offset or
  credit). `what` names the thing that ends.
- `hearing`: a public hearing, or a conference at which parties appear (the USITC's staff conference). A hearing
  over several days: its first day.
- `comments_close`: the last day for written comments, briefs or other written submissions. Each deadline is its
  own entry (comments, rebuttal comments, prehearing briefs, posthearing or postconference briefs); `what` names it.
- `hearing_requests_close`: the last day to ask to appear at a hearing or conference.
- `determination_due`: the day a determination is due; `what` says whose and which.
- `other`: any other deadline or scheduled step (a vote, a report due, entries of appearance, a review).

Not a date to label:

- a past event (the signature, the publication as such, the petition's filing);
- a period of investigation or review;
- the start or deadline of an earlier or another action mentioned as background.

## The label

One JSON file:

```json
{
  "doc_id": "fr:2026-00001",
  "guideline": "v1",
  "all_partners": {"value": false, "quote": ""},
  "countries": [{"country": "CN", "role": "subject", "quote": "products of China"}],
  "goods_lists": [
    {"role": "exempt", "under_heading": "9903.01.32", "where": "Annex II", "what": "shall not apply to ... Annex II",
     "count": 1039, "count_exact": false, "first_code": "0508.00.00", "last_code": "9706.10.00", "codes": []}
  ],
  "rates": [
    {"rate_percent": 25, "applies_to": "all", "applies_to_kind": "all", "status": "sets", "rows": null,
     "quote": "an additional ad valorem rate of duty of 25 percent"}
  ],
  "dates": [
    {"kind": "effective", "date": "2026-08-22", "what": "the additional duty starts",
     "quote": "on or after 12:01 a.m. eastern daylight time on August 22, 2026"}
  ],
  "unsure": [{"field": "rates", "value": "15", "why": "a ceiling or the rate set: the text reads both ways"}],
  "notes": ""
}
```

An empty field is `[]`. `notes` is one sentence on anything that kept you from reading a field (a table printed as
an image, a list cut off), else "".
