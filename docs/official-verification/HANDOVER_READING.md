# Hand-over: what a model read from the official documents, for the web app

2026-12-10, for the agent working on `src/frontend-app`. The API on `feat/official-verification` now sends `read` on
every measure it shows: rates, countries and dates that a model read from the measure's documents where the
registry's rules read none. The page does not show them yet. Nothing is deployed. Background:
[PLAN_READING.md](PLAN_READING.md), step 5.

## What the values are

- **The reader.** A model (gemini-3.8-flash, prompt `reading-v4`) read each official document once. Every value comes
  with the words it was read from, and a code check confirmed that the text contains the value.
- **What is added.** Where the rules read no country or date in a document, the model's values are added to the
  measure. Where the rules read different values, the rules' values are the ones served. A rate is added wherever
  the rules do not hold it, whatever they read in that document (since 2026-12-12: the rules' rates took scope text
  and background figures, [KNOWN_ISSUES.md](KNOWN_ISSUES.md)), and `review` never names rates.
- **Display only.** These values are shown beside the record's own and marked "read by a model". Matching to a
  user's lanes, alerts, `next_date`, the news linker, forecasts and their settlement all ignore them, and the page
  must not use them to filter, sort, match or count either.

How good they are, measured on 80 sealed test documents scored once:

| Field | Precision | Recall | Rules' recall |
|---|---|---|---|
| Rates | 1.00 | 0.97 | 0.34 |
| Countries a measure falls on | 0.96 | 1.00 | 0.24 |
| Dates | 0.897 | 0.91 | 0.25 |

Dates fell short of the 0.90 precision the plan asked for. They are served because the user decided to take them
anyway, against the adoption rule.

## The field `read`

The shape is the same on every endpoint. It is `null` when the record holds no reading for the measure. A
measure's documents that were not public yet at the endpoint's time (below) do not count.

```text
read:
  read_by: "model"; model: "gemini-3.8-flash"; prompt: "reading-v4"; fingerprint: "a9c6e05c9afe2b46"
  rates:     [ {rate, status, applies_to, applies_to_kind, quote, + source} ]
  countries: [ {country, quote, + source} ]          a country once
  dates:
    ahead:   [ {kind, date, time, what, quote, + source} ]   day on or after the endpoint's day, soonest first;
                                                             empty for a measure that has ended
    starts:  [ ... ]    kind effective or in_transit_cutoff, before that day, newest first
    ends:    [ ... ]    kind end, before that day, newest first
    more:    int        the model's other dates, which are not sent (past deadlines, hearings, ITC steps)
  review:    ["rates" | "countries" | "dates"]   the model read other values than the rules in a document:
                                                 the record's values stand
source:  doc_id, date_of_document (YYYY-MM-DD), measure_id, source_label, url, read_by: "model"
```

| Field | Meaning |
|---|---|
| `rate` | Percent. AD/CVD rates are one per company: `applies_to` names it ("China-Wide Entity"); `applies_to_kind` is company, product, country, all or other |
| `status` | `sets` or `proposes` |
| `country` | ISO alpha-2 code (`EU` for the European Union) |
| `kind` | effective, in_transit_cutoff, end, hearing, comments_close, hearing_requests_close, determination_due, other |
| `date`, `time` | The day (YYYY-MM-DD) and, when the document gives one, its time in the document's words ("5:00 p.m. Eastern Time") |
| `what` | The model's words for what happens that day. Always show it: an `effective` day is the day a document applies from. On an AD/CVD initiation or a USITC institution notice, that is the start of the investigation, not of duties |
| `quote` | The document's words, cut at 240 characters |
| `measure_id` | The measure the value is on. In a merged block (a row of AD/CVD cases, an alert on several measures), it says whose value it is |

## Endpoints

| Endpoint | Where | As of |
|---|---|---|
| `GET /v2/official` | `items[].read` | The record's build time (the response's `as_of`) |
| `GET /v2/official/{measure_id}` | `read` | The record's build time |
| `POST /v2/official` | `in_process.items[].read`, `in_force.items[].read` | The page's time (the response's `as_of`) |
| `POST /v2/official/alerts` | `items[].read` | The alert's moment (`at`) |
| `POST /v2/stories` (and `/v2/explain`'s result) | `items[].storyline.official.links[].read` | The feed's time |
| `GET /v2/verify/{run_id}` | `result.measures[].read`, `result.looked_at[].read` | The time the check asked about (`result.record.as_of`) |

Notes:

- **GET responses.** `GET /v2/official` used to return each measure exactly as `measures.json` holds it. Its `read`
  is now the block above, not the record's internal one (that one, with `agrees`, `held` and `elsewhere`, stays in
  the file).
- **Rows of cases.** On `POST /v2/official`, a row of AD/CVD cases on one product (`cases` not null) has one merged
  `read`: every case's rates (AD margins and CVD subsidy rates, told apart by `measure_id`) and their shared dates
  once. The entries of `cases[]` carry no `read` of their own.
- **Alerts.** An alert's `read` covers all its measures, as they stood at its moment. A date that was ahead then
  is still in `ahead` there.

## A real example

`GET /v2/official/adcvd-c-570-239` (Certain Choline Salts from China, countervailing duty), on the record of
2026-12-10:

```json
{
 "read_by": "model", "model": "gemini-3.8-flash", "prompt": "reading-v4", "fingerprint": "a9c6e05c9afe2b46",
 "rates": [], "countries": [],
 "dates": {
  "ahead": [
   {"kind": "comments_close", "date": "2026-12-11", "time": "5:00 p.m. Eastern Time",
    "what": "deadline to submit rebuttal briefs",
    "quote": "Rebuttal briefs, limited to issues raised in the initial case briefs, may be submitted no later than December 11, 2026.",
    "doc_id": "fr:2026-24180", "date_of_document": "2026-11-27", "measure_id": "adcvd-c-570-239",
    "source_label": "Federal Register",
    "url": "https://www.federalregister.gov/documents/2026/11/30/2026-24180/certain-choline-salts-from-the-peoples-republic-of-china-preliminary-affirmative-countervailing-duty",
    "read_by": "model"}
  ],
  "starts": [
   {"kind": "effective", "date": "2026-11-30", "time": "",
    "what": "effective date of preliminary affirmative countervailing duty determination and suspension of liquidation",
    "quote": "DATES: Applicable November 30, 2026.", "doc_id": "fr:2026-24180", "date_of_document": "2026-11-27",
    "measure_id": "adcvd-c-570-239", "source_label": "Federal Register", "url": "https://www.federalregister.gov/documents/2026/11/30/2026-24180/…",
    "read_by": "model"},
   {"kind": "effective", "date": "2026-07-14", "time": "", "what": "effective date",
    "quote": "DATES: Applicable July 14, 2026.", "doc_id": "fr:2026-14519", "date_of_document": "2026-07-17",
    "measure_id": "adcvd-c-570-239", "source_label": "Federal Register", "url": "https://www.federalregister.gov/documents/2026/07/20/2026-14519/…",
    "read_by": "model"}
  ],
  "ends": [], "more": 7
 },
 "review": ["dates"]
}
```

The record's own fields for this case have no rate and no `next_date`. The model adds the rebuttal-brief deadline
ahead, and the day the preliminary CVD rates started being collected. The second start (14 July) is the initiation's
applicable date: this is why `what` must be shown.

A rate (`adcvd-a-570-198`, Temporary Steel Fencing from China, antidumping; one of 4):

```json
{"rate": 184.27, "status": "sets", "applies_to": "China-Wide Entity", "applies_to_kind": "company",
 "quote": "China-Wide Entity............................. | ................................ | * 184.27 | 184.25",
 "doc_id": "fr:2026-05004", "date_of_document": "2026-03-13", "measure_id": "adcvd-a-570-198",
 "source_label": "Federal Register", "url": "https://www.federalregister.gov/documents/2026/03/16/2026-05004/…",
 "read_by": "model"}
```

A country (`export_control-rin-0694-ak59`, Additions to the Entity List; one of 3):

```json
{"country": "MY", "quote": "adding 7 entities to the Entity List, under the destinations of Malaysia, Singapore, and Thailand",
 "doc_id": "fr:2026-23999", "date_of_document": "2026-11-23", "measure_id": "export_control-rin-0694-ak59",
 "source_label": "Federal Register", "url": "https://www.federalregister.gov/documents/2026/11/25/2026-23999/additions-to-the-entity-list",
 "read_by": "model"}
```

## How to show it

- **Mark.** Mark every such value "read by a model" and keep it apart from the record's own values. Let the reader
  open `quote` with the document (`source_label`, `date_of_document`, link to `url`).
- **Rates.** Show them after the record's `rates` (where the endpoint has them), each with its `applies_to`
  ("China-Wide Entity: 184.27%"). An AD case can carry several: show two or three and "n more".
- **Countries.** Show them after the record's `countries`. They never replace `all_partners`, and a measure that
  reaches every partner gets none from the model.
- **Dates: which kinds to show.**
  - Show every kind in `ahead`. On a card, show the record's `next_date` first, then the two or three soonest
    model dates. In a measure's own view, show all of `ahead`.
  - From `starts` and `ends`, show the newest of each on a card, and all of them in a measure's view.
  - Do not show past comment deadlines, past hearings or past USITC steps; the API leaves them out. `more` counts
    them: "and n more dates read from its documents".
  - Show each date with `what` and `time`. Suggested labels:

    | `kind` | Label |
    |---|---|
    | effective | applies from |
    | in_transit_cutoff | in-transit cutoff |
    | end | ends |
    | hearing | hearing |
    | comments_close | comments or briefs due |
    | hearing_requests_close | requests to appear due |
    | determination_due | determination due |
    | other | `what` alone |

  - A model's date is what its document said on `date_of_document` ("per the notice of 27 Nov 2026"). A later
    notice may have moved it: the record's `next_date` follows such changes, and these dates do not. The record's
    `next_date` remains the measure's next date.
- **Review.** `review` is for us, not for a user's card. If it is shown at all, put it in a measure's own view: "A
  model read other dates in one of its documents; the record's are shown."

## How many measures gained something

On the record rebuilt 2026-12-10 (357 measures, 1,225 of 1,228 in-scope documents read). These counts come after the
three fixes to the merge described under "Known doubts" (the third, for a shared notice's dates, on 2026-12-10):

| Field | Measures that gained one | Of which the rules had none | Values |
|---|---|---|---|
| Rates | 133: 131 AD/CVD, 1 safeguard, 1 Section 301 | 126 | 327 (318 of them one company's) |
| Countries | 23: 20 export controls | 23 | 156 |
| Dates | 301: 271 AD/CVD | 12 | 3,966 |

The dates are served by the user's decision against the adoption rule (precision 0.897 of the 0.90 asked).

Shaped as the API sends them at the record's time (2026-12-10):

- 54 measures have dates ahead (232 dates);
- 274 have starts (707);
- 170 have ends (237);
- 2,790 dates are only counted in `more`;
- 220 measures have a `review` mark.

`read` is about 2.6 KB per measure at the median and 24 KB at most.

## Known doubts

A hand check found two country readings doubtful. Both are served as read:

1. **`export_control-rin-0694-ak50`** (Addressing Remote Access to Advanced Semiconductors): `AE`, from
   `fr:2026-23529`, quoted "as well as the United Arab Emirates". The sentence lists destinations excluded from the
   new license requirement ("excluding destinations specified in Country Groups A:5 or A:6, as well as the United
   Arab Emirates"), so the UAE is probably exempt rather than subject.
2. **`export_control-rin-0694-aj72`** (Unmanned Aircraft Systems supply chain): `VE`, from `fr:2024-30209`, quoted
   "Venezuelan politician Nicolás Maduro (Maduro Regime)". The rule names the regime as a foreign adversary, not
   Venezuela as a country.

The hand check also found two problems in the merge, and a look at the page a third; all are fixed:

- **Joint notices.** AD and CVD orders printed in one notice lent each case the other's rates. An AD/CVD case now
  takes rates only from documents that are its own.
- **All-partner measures.** On a measure that reaches every partner, the model read the partners a proclamation
  names as subject countries. In the Section 122 surcharge, these were the countries it exempts. Such a measure now
  keeps its reach, and those countries are held, not shown.
- **Dates on shared notices.** An AD and CVD order notice states both cases' provisional periods, and a notice on
  several countries' cases gives each country's deadlines; every case got all of them (the fencing CVD case showed
  the AD case's provisional period). A case now gets a shared notice's date only when the model's words for it
  (`what`) do not name only the other kind (for a start or an end) or only other cases' countries. 104 dates on 62
  cases moved out; none was still ahead. A date whose words name no case still goes to every case on the notice.

One problem is not fixed. Where the rules read a wrong rate in a document, such as a scope's "99.99 percent silicon",
the model's rates from that document are held. That holds 326 values on 40 measures, 32 of them AD/CVD cases, and
38 of those measures show no model rate at all. See [KNOWN_ISSUES.md](KNOWN_ISSUES.md), issue 1.
