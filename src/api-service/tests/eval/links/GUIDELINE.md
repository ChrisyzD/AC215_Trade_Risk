# Linking news to official measures: labelling guideline

Reference labels for the storyline linker (step 2 of `docs/official-verification/PLAN.md`). The labellers are blind:
they never see the linker's output. Version 2, 2026-12-02: the user's rule that a link rests only on evidence in the
report itself, never on timing or context (version 1, of the same day, also let a label follow from the goods,
countries and dates leaving one measure, and from a law to the action carrying it out without a shared name; its
labels are kept in `labels_v1.jsonl`). The second round (2026-12-05, `dev2` and `test2`) uses the same version; only the
sentence on what the record holds changed, since the record now starts a measure at USTR's announcement or the
ITC's investigation and each round is labelled against its own build.

<!-- labellers: from here -->

## The task

You get a storyline: a group of news reports, in time order, that a rule grouped as one development. Each report has a
title, a source, the time it was seen, its URL, a short summary, and the fields a model read from it (who acts, on whom,
the kind of measure, its stage, the goods, a date). The summary and the fields are a model's reading of the article and
can be wrong; the title and URL are the article's own.

You also get the official record: every US trade measure that the Federal Register, the White House, USTR, CBP and
the USITC documented from 2025 to the day the record was built (the first line of measures.txt), each with an id, its
legal basis, the countries it names, its dates and the titles of its documents.

For **every report**, list the official measures it is about. A report about none gets an empty list. The storyline is
about the union of what its reports are about.

## When a report is about a measure

A report is about a measure when that measure is what the report reports on: its threat or announcement, its proposal,
its decision, its start, a delay, a suspension, a change of scope or rate, its end, a court case or refunds over it,
or its effects when the report attributes them to that measure. A measure mentioned only as background is not enough.

**The evidence must be in the report.** List a measure only when the report itself (its title, its URL, its summary
or the model's reading of it) carries at least one of these, and it matches the record:

- the measure's own name, or the name of the law it carries out ("Section 301 China-built vessel fees"; the Lindsey
  O. Graham Sanctioning Russia and Iran Act);
- its legal basis (Section 232, 301, 338, 122 or 201, IEEPA, antidumping, countervailing, the Entity List or another
  export-control rule), with goods or countries that narrow it to this measure;
- specific goods it covers (Canadian dairy, polysilicon), a duty rate it sets, or the date of one of its steps. A
  rate or a date counts when it fits this measure and no other measure the report's countries and goods would fit.

Never link on timing or context. "US tariffs on Canada" or "Trump's tariffs", with nothing more, is about none, even
when only one measure on that country is in force at the time. "The trade truce was extended" is about none unless
the report names what was extended (the port fees on Chinese-built ships, the affiliates rule).

**Before the official document.** A threat, a leak, a bill or an announcement counts when the measure appears in the
record within 90 days after the report and the report carries the evidence above. A report on a bill or a law is
about the action that later carries it out only when the report names the law and the action's title names the same
law (the Graham Russia sanctions bill, and "Implementing the Lindsey O. Graham Sanctioning Russia and Iran Act of
2026"). With no shared name, or nothing in the record within 90 days, the report is about none, whatever rate or
date it gives. A report names the law when it uses the law's own name or a plain description of it together with a
word for a bill or a law: "the Graham bill", "the Sanctioning Russia Act", "the Russia sanctions bill", "the Russia
sanctions law" all name that Act. "Russia sanctions", "sanctions from hell" or "tariffs on buyers of Russian oil",
with no word for a bill, an act, a law or legislation, do not.

**Several measures.** One report can be about several: a suspension that covers three proclamations, a deal that
changes the duties of two measures. List each. Measures are kept apart in the record as follows, and so are your labels:

- Section 232: one measure per product family (steel, aluminum, copper, autos and parts, trucks, lumber, ...).
- Section 301: one measure per investigation (USTR docket).
- Antidumping and countervailing duties: one measure per case, that is per product, country and kind (AD or CVD).
  A report on "anti-dumping duties" or "dumping" is about the AD case; on "countervailing" or "anti-subsidy" duties,
  the CVD case; on both, or on "duties" without saying which, both cases of that product and country, if both are in
  the record.
- Presidential actions (IEEPA, Section 122, 338, other proclamations and orders): one measure per signed action; its
  modifications, suspensions and its ending sit on its timeline.
- A group the record keeps apart (the Section 338 duties on Canada, three proclamations; the import bans on Canadian
  goods, three more): a report that names the group lists every measure of it; a report that names goods lists only
  the measures on those goods.
- IEEPA tariffs in general (their refunds after the Supreme Court's ruling): a report that names IEEPA or the
  reciprocal tariffs, and no country, is about the all-partners reciprocal tariff measure only; a country named that
  has its own IEEPA measure adds that measure. A refund report that names no legal basis is about none.

**Not US measures.** A report on another government's measure (Canada's retaliation, India's response) is about none,
even when it reacts to a US measure.

**Not in the record.** The record holds trade measures of USTR, Commerce (BIS export controls, AD/CVD), the USITC, CBP
and the President. It does not hold Treasury (OFAC) sanctions designations, FDA or USDA import rules, FCC lists or
visa rules. A report about those is about none. So is a report on a bill, unless it names a law that an action in
the record carries out (above).

## What to write

One JSON line per storyline:

```json
{"storyline": "sl-...", "reports": {"<report id>": ["<measure id>", ...], ...},
 "none": null, "unsure": [], "note": ""}
```

- `reports`: every report id of the storyline, each with its list (empty when about none).
- `none`: only when every list is empty, why: `"not_in_record"` (a US measure of a kind the record does not hold),
  `"not_yet_official"` (a US measure of a kind the record holds, with no document by 90 days after the last report),
  or `"no_specific_measure"` (no single US measure: tariffs in general, commentary, another country's measure).
- `unsure`: the measure ids you listed but are not sure of, and any you left out but nearly listed.
- `note`: one sentence on anything a checker should know (optional).

<!-- labellers: to here -->

## Notes for the team

- Labels are per report, so they survive a change of storyline grouping (step 7 replaces `storylines.py`): a storyline's
  label is the union of its reports' labels.
- The record the labellers saw is frozen in `measures.json.gz` (built 2026-12-02 02:5x UTC from
  `registry official-build`). Every storyline's last report is from September 2026, so the record covers each
  storyline's last report plus at least 66 days, not the full 90; a measure first documented after 2 December is
  missing from the labels.
- The labellers see what the linker sees (titles, summaries and layer 3's fields), not the articles' full text.
