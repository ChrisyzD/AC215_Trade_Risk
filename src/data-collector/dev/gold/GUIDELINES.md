# Gold labeling guidelines — Trade Risk Weekly (week 2026-10-12 → 2026-10-18)

You are producing the **gold standard** ("the correct answer") that three automatic news filters will be scored against. Accuracy matters more than speed. Read every item yourself and decide each one individually. **Do not write scripts, regexes or keyword rules to label items** — every label must be your own judgment of that specific item.

## The product (what "relevant" means)

Trade Risk Weekly is a weekly brief for **US small importers** (e.g. Amazon/Shopify brands that import goods from China, Vietnam and elsewhere). It warns them about **government trade-policy events** that could change what it costs, or whether it is possible, to bring goods into the United States.

## What you see per item

GDELT GKG gives no article body, only: `title`, `source` (site), `url`, `locations` and `organizations` (machine-extracted from the body, can be noisy), `date`. The URL slug often reveals more than the title — use it. Some titles are not English; read them in their language. If the information is not enough to be sure, make your best call and set `confidence` low and `title_sufficient` false.

## Fields to output

### 1. `trade_measure` (true/false)
True when the article's **main subject** is a specific government trade-policy measure, or a concrete development in one: a threat or floated idea, a proposal, an investigation, a decision, a measure taking effect, its suspension/waiver/removal, a court ruling on it, a trade negotiation or deal, or the reported effects of / reactions to a named measure (e.g. "farmers hit by Trump's tariffs").

Counts as trade measures: tariffs and duties; import bans, quotas, licences; export bans, taxes, quotas, export controls; anti-dumping, countervailing, safeguards; trade agreements and negotiations; **trade-related** sanctions (embargoes, bans on buying/selling goods such as oil or diesel, sectoral sanctions, secondary tariffs); de minimis rules; customs rules; rules of origin; trade-related subsidies or local-content rules.

False when:
- trade is only mentioned in passing; the main story is something else (war, elections, a crime, a sports "trade", stock trading, a company's results)
- sanctions are only asset freezes / travel bans / listings of individuals or entities with no restriction on trading goods (e.g. "EU sanctions 1,600 Russians" = false unless the title/url indicates trade restrictions)
- general economy, prices, shipping or supply-chain news with no specific government measure as the subject
- public procurement tenders, domestic regulation not about cross-border trade

### 2. `us_import_impact` (true/false)
True when the measure could plausibly change the **cost, legality or availability of goods imported into the United States**. Typical true cases:
- the US imposes, raises, cuts, delays, waives or negotiates tariffs / bans / quotas / de minimis / AD-CVD on imports
- US trade deals or talks that change terms for goods entering the US (US–India deal, US–Vietnam, etc.)
- US sanctions or waivers that restrict or allow importing goods from a country (e.g. Russian oil/diesel)
- another country's **export** restrictions on goods the US buys (e.g. China export controls on rare earths / tech)

Typical false cases: other countries' import tariffs (EU tariffs on Chinese EVs, India duties on steel) unless they clearly involve goods heading to the US; US **export** controls (chips to China) — affects US exporters, not importers; retaliatory tariffs on US exports. Set false whenever `trade_measure` is false.

### 3. `relevant` (true/false)
`relevant = trade_measure AND us_import_impact`. This is the primary benchmark label.

### 4. `instrument`
One of: `import_barrier` (tariffs, import bans/quotas/licences, de minimis), `export_barrier` (export bans/taxes/controls), `trade_defence` (anti-dumping, countervailing, safeguards), `sanctions` (trade-related sanctions/embargoes), `trade_agreement` (deals and negotiations), `subsidy_or_localisation`, `other_measure`, `none`. Must be `none` iff `trade_measure` is false.

### 5. `stage`
One of: `rumor` (floated, threatened, speculated), `proposal` (formally proposed, under consultation, investigation opened, negotiation ongoing), `passed` (decided/signed/announced with a future start date), `in_force` (already applying), `suspended_or_lifted` (waived, paused, delayed, removed, struck down), `not_applicable` (iff `trade_measure` is false). When an article reports a reaction to or effect of a measure, use that measure's stage.

### 6. `direction`
`restrictive` (makes trade harder/costlier), `liberalising` (makes trade easier/cheaper: cuts, waivers, deals that lower tariffs, sanctions relief), `mixed_or_unclear`, or `not_applicable` (iff `trade_measure` is false). Waiving/delaying sanctions or tariffs is `liberalising`.

### 7. `implementer`
The government acting, as a short code: `US`, `EU`, `CN`, `IN`, `CA`, `MX`, `GB`, `JP`, `RU`, other ISO-2 code, or `multi`; `none` iff `trade_measure` is false.

### 8. `confidence`: `high` | `medium` | `low` — how sure you are about `relevant`.
### 9. `title_sufficient`: true/false — could you decide from the information given, without needing the article body?
### 10. `note`: one short English sentence explaining the call. Required when `relevant` is true or `confidence` is not high; otherwise may be "".

## Worked examples
- "Trump waives most Russia sanctions and tariffs days before they were to take effect" → trade_measure true, us_import_impact true, relevant true, sanctions, suspended_or_lifted, liberalising, US.
- "China moves to curb tech exports, citing national security risks" → true, true, true, export_barrier, proposal (or passed if announced as decided), restrictive, CN.
- "EU sanctions nearly 1,600 Russian people and firms linked to drone and missile parts" → listings of entities: trade_measure false (unless clearly a goods ban), relevant false, confidence medium.
- "GOP faces midterm backlash from factory workers hit by Trump's tariffs" → true, true, true, import_barrier, in_force, restrictive, US (effects of a named in-force measure).
- "Yankees trade pitcher to Dodgers" → all false / none / not_applicable, high.
- "Canada's exports to the US fell 3% in August" → trade_business news without a measure as subject: trade_measure false.
- "India imposes anti-dumping duty on Chinese steel" → trade_measure true, us_import_impact false, relevant false, trade_defence, in_force, restrictive, IN.
- "US expands chip export controls to China" → trade_measure true, us_import_impact false, relevant false, export_barrier.

## Output format
One JSON object per line (JSONL), one line per input item, same `id`, keys exactly:
`id, trade_measure, us_import_impact, relevant, instrument, stage, direction, implementer, confidence, title_sufficient, note`
