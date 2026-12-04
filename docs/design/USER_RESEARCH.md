# Who reads this product, what they already read, and the design rules that follow

The interface was first built feature by feature. A reader from the trade profession could not tell what the key
point of a page was, and found the large, heavy, tightly set headings oppressive. This document is the research done
before the redesign (28 November 2026) and the rules the front end now follows. Every page is checked against it.

Evidence labels: **strong** = a primary survey, standard or page read directly; **medium** = reputable press or a
survey seen through a summary; **weak** = vendor text, job guides, anecdote. What could not be found is listed at the
end, so nothing here is claimed beyond its evidence.

## 1. The users

| | Owner of a small importer | Trade compliance manager | Sourcing or procurement manager |
|---|---|---|---|
| Company | Small firm; customs handled by a broker | Mid-size or large; surveyed firms mostly above USD 200m revenue | Mid-size to large |
| Accountable for | Margin, cash, ordering | Classification, origin, valuation; entries that stand up | Supplier cost and continuity |
| What a tariff or a route disruption makes them decide | Reprice, cut volume, pull an order forward, shift supplier | Reclassify, use an FTZ or duty deferral, brief finance | Renegotiate, re-source |
| On what time scale | Days to weeks | Hours for a filing, weeks for strategy | Months (46% say a significant change takes 7 to 12 months) |
| Opens the product when | A headline breaks and a container is on the water | The morning after a proclamation, before the weekly cross-functional update | Before a supplier negotiation or a reorder |
| Must get in the first 10 seconds | Does it hit my goods from my origin, from what date, are goods already loaded exempt | Legal status, goods and countries affected, effective date, the source | Is it in force or only threatened; what else moved on this origin |
| Evidence | Strong on what they do, weak on how they work | Strong | Medium to weak |

What the evidence says about how they work:

- **Their work happens in email and Excel.** 61% of forwarders manage rates in Excel; 84% quote and 78% book by email
  or phone. Job guides list Outlook, Excel and an ERP as the tools open all day (weak, but consistent).
- **Almost none has a tool for this.** Among large-company trade teams, 56% use an ERP and 54% a visibility tool, but
  7% use software to manage tariff changes (strong: Thomson Reuters 2026 Global Trade Report, n=225).
- **They learn late, by hand.** Brokers and importers "scour the White House website or even rely on news reports".
  Notice used to be weeks; in 2025 it was sometimes hours.
- **Their first questions are fixed.** What will the duty be and should I ship or wait; is my cargo already in
  transit; is it law yet. A threat that is not published is "noise, not law".
- **Their words.** HTS or HS code, country of origin, duty rate, effective date, entry, on the water, landed cost,
  and the legal instrument by name (Section 232, Section 301). An action is named by its instrument and its status.
  "Storyline" appears in no source read; "development" only as generic prose.
- **What they complain about.** Official feeds miss nothing but leave the filtering to the reader; critical notices
  get lost among hundreds of irrelevant ones.
- **What they trust.** The official document and its identifier. They separate an announcement from published law.

## 2. What they read every working day

Looked at directly: Maersk customer advisories, CBP CSMS messages, Federal Register notices, the USTR press list, EU
Access2Markets news, the UK Trade Remedies case table, a customs broker's daily trade report, an advisory-firm trade
alert, the USITC tariff schedule, a JMIC maritime security advisory. Described from summaries only: UKMTO warnings,
other carriers, Flexport's tariff simulator, visibility and risk tools.

| Form | How it is built |
|---|---|
| Carrier advisory | A flat, newest-first list: title, date, category. The title names the lane or the measure and a status verb ("London Gateway Port: Empty Container Acceptance Resumed"). A running situation is one thread with numbered updates ("Middle East Operational Update 56"). Rates are a table with Effective and Expiry columns. No severity colour, no icons. |
| CBP CSMS message | A number that practitioners cite ("CSMS # 70422566"), a subject line, a time stamp with its time zone, a purpose sentence, then bullets and steps. No colour at all. |
| Federal Register notice | Fixed labelled fields in a fixed order: AGENCY, ACTION, SUMMARY, DATES, CONTACT. Dates exact to the minute with the time zone. |
| UK trade remedies cases | A sortable table: case number, case, commodity, country, type, initiated, updated. Active and completed are separate tabs. |
| Broker's daily report | Dated rows: a bold headline with the measure, a number, a stage verb and who is affected ("Section 301 Tariffs of 15 to 40 Percent Proposed on 14 Trading Partners"), and one or two topic tags that are legal instruments, not themes. |
| Maritime security advisory | A serial and an update number; a named five-step threat scale where colour sits only on the word; sections marked "(No change)"; indicators as a baseline against now ("usually about 138 a day"; "last 24 hours: 5 vessels"); the source named by its role, "Verified" used as a value. |
| Risk tool (one screenshot) | A list beside a detail pane; status tags; start, last update and end dates; tables of what of mine is affected. |

What recurs, and what this product adopts:

1. A one-line title that names the measure or the place and its status. No adjectives.
2. A block of labelled facts before any prose: who acts, on whom, on what goods, status, dates.
3. Two dates on every item: when it was last reported, and when it takes effect.
4. Status as a procedural word (rumoured, proposed, adopted, in force; ongoing, resolved), as a small text tag.
5. Colour only on a status word or a small dot. Everything else is neutral.
6. Dense rows with fixed positions, newest or most important first.
7. One thread per situation, updated, with a count of reports; not one item per report.
8. A baseline beside every number ("145 in the last 24 hours, 193 the day before"; "usually 1 in 50").
9. The source named and linked, with the date of each report.
10. A short action paragraph at the end.

What reads as a consumer app or a marketing page to this reader, and is not used: card grids, hero numbers, large
rounded colour blocks, a percentage with no scale or record, relative time alone, question or clickbait headlines,
thematic categories in place of instruments and lanes.

## 3. What research on professional interfaces says

- **Rows, not cards, for ranked items.** A list puts each attribute in a fixed place and fits more on a screen; cards
  hide rank and make comparison harder (NN/g).
- **Two levels only: the row, then its detail,** opened in place. What is on the first level is read as what matters.
- **Type gets lighter and looser as it gets larger.** IBM Carbon, Material, GOV.UK and Atlassian set large headings
  at weight 300 to 400 (Atlassian bold, capped at 32px) with line-height 1.1 to 1.3. The first design set 40 to 58px
  at weight 700 with line-height 1.0 and tightened letter-spacing: outside all four. Tight setting causes visual
  crowding (legibility research, moderate evidence). When everything is bold, nothing is emphasised.
- **Emphasis comes from space, not mass.** Two weights; headings marked by the space around them.
- **Line length** 45 to 90 characters; comprehension was best near 55.
- **Colour.** One accent for links; a small severity set; never colour alone (WCAG 1.4.1); yellow fails contrast as
  text on white.
- **Alerts.** Each needs a defined response and must say why it is shown; the top priority is rationed (alarm
  management targets about 5% high); repeats destroy attention (clinicians override 49 to 96% of repeated drug
  alerts), so one thread per situation; say what changed since last time.
- **Likelihood.** A fixed verbal scale always with its numbers; the base rate as a natural frequency with its
  reference class; no false precision; likelihood kept apart from advice.
- **Writing.** The bottom line first; sentences of 15 to 20 words; labels for facts, prose for reasons; dates as
  "4 June 2026" with the time zone when a time matters.

## 4. The rules the front end follows

**Words.** An item is an "update"; a set of reports on one thing is that thing, named ("US tariffs on Canada").
"Storyline", "development", "brief" and "Monday" are not used on the page. Stages are written as words: rumoured,
proposed, adopted, in force.

**Order on the news page.** What is in effect or under way comes first, apart from what is only proposed, threatened
or in talks: the reader's first sort is law against noise.

**A row** (collapsed), in this order: status tag · what it is (instrument, who on whom, or place) · last reported;
the title; the line of the reader's trade it affects and how; then labelled facts: effective date, next step, how
much has been reported.

**The detail** (opened in place): key facts as label and value; why the reader is shown it; where it stands as named
steps; how likely the next step is, with the record; what to check, as verbs; the reports with source and date; a
way to copy it as text for an email.

**Type.** One neutral sans (Inter). Page title 26/34 at weight 600; section title 17/24 at 600; row title 17/24 at
600; body 15/23 at 400; labels 12/16 at 500; meta 13/18 at 400. Two weights. No heading above 28px anywhere in the
product. Letter-spacing never tighter than −0.01em. Prose capped at 68 characters. Figures and dates in tabular
numerals.

**Colour.** Off-white page, white surfaces, 1px dividers, near-black text, one blue for links. Status: a dot beside a
word (red-orange for in force or under way and direct, amber for proposed, grey otherwise). No filled colour panels.
Yellow only as a tint.

**Shape and space.** Radius 8px at most, no shadows. Spacing from 4, 8, 12, 16, 24, 32, 48. Rows separated by a
line, sections by 32px.

**Pictures.** A picture is used only where it answers the reader's question faster than a sentence. One so far: the
reader's lanes on a map, each as the usual way between the two countries, with the straits and canals it passes and
the ones a disruption is reported at (maritime advisories carry such a map). Land and lines are neutral; colour is the
status of what is on a lane, as on the rows, and never the only signal: the legend, the names and the sentence under
the map say the same. Routes are indicative (two countries, not ports), and the map says so. No news heat maps, pie
charts or gauges.

**Numbers.** No number is the largest thing on a page. A likelihood is a named band with "x of y" behind it.

## 5. What could not be found

Desktop against mobile use; time in spreadsheets against dashboards; how much WeChat or WhatsApp carries trade
alerts; how late users learn of a change, as a measured figure; trade users' attitude to probabilities or to
AI-written summaries; any survey that quantifies alert fatigue in supply-chain tools; how exporters' sales staff and
import coordinators work beyond job descriptions. No first-hand practitioner forum threads were found. Whether
"update" reads better than "development" to real users is an inference from the sources' own wording, not a test.

## Sources

Users: NY Fed 2025 Small Business Credit Survey (Liberty Street Economics, tariff effects on small businesses);
Freightos and Clearit small importer survey, November 2025; Thomson Reuters Institute, 2026 Global Trade Report;
KPMG, Supply chains under pressure; Reuters feature on customs brokers, June 2025; WebCargo forwarder poll; Inside
Logistics on booking by phone and email; British Chambers of Commerce trade survey 2024; Simple Forwarding, "Tariff
threats vs the Federal Register"; Fortune, "How tariffs are paid", April 2025.

Forms: maersk.com/news/category/advisories; cbp.gov Cargo Systems Messaging Service and its archive;
federalregister.gov document 2026-22867; ustr.gov press releases; trade.ec.europa.eu/access-to-markets news;
trade-remedies.service.gov.uk public cases; strtrade.com trade report; bdo.com trade insights; hts.usitc.gov; JMIC
advisory note update 026; everstream.ai product screenshot.

Design: Nielsen Norman Group on the F-pattern, cards, progressive disclosure, data tables, complex applications,
plain language for experts, the inverted pyramid; Butterick's Practical Typography; the type scales of IBM Carbon,
Atlassian, GOV.UK and Material 3; Carbon's status indicator pattern; WCAG 2.2 on contrast and use of colour; Dyson
and Haselgrove 2001 on line length; Dobres et al. 2016 and 2018 on legibility; van der Sijs et al. 2006 and Ancker
et al. 2017 on alert override; ISA-18.2 and EEMUA 191 through vendor papers; ICD 203 on analytic standards; Budescu
et al. 2014 on verbal probability; Gigerenzer et al. 2008 on natural frequencies; van der Bles et al. 2020 on
communicating uncertainty; the GOV.UK style guide on dates and numbers.
