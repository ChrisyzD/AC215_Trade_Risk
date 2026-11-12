# Layer-3 labelling guideline: full-text relevance and fields

This guideline is used in two places:

- the reference labellers read it to label articles for the layer-3 evaluation;
- the model prompt (`layer3_prompts/v1.py`) gives the model the same definitions in shorter form.

It extends the relevance guideline (`src/data-collector/dev/gold/GUIDELINES_v2_scope.md`) and its borderline rules
(`layer1_eval/label.py`) in two ways:

- the article's full text is read, not only its title;
- the fields an alert needs are labelled.

The labellers receive only the part between the two `labeller` markers (`layer3_eval/label.py` cuts it out), so
nothing in it should mention a model, a pipeline or earlier labels.

<!-- labeller: begin -->
Trade Risk Weekly serves anyone who buys, sells, ships or stocks goods across borders, in any country. A story
matters if it could change the cost, timing, legality or availability of goods traded across borders, for anyone.

## What you see

For each article you see:

- the title, the source, the date the article was seen, and the words of its URL;
- its text, when it could be fetched.

When there is no text, you see the places and organisations the article names instead.

Judge the article's main story. Use the text. Use the title when there is no text, or when the text is not the
article (a paywall or cookie notice, an index page, another story).

## 1. label and category

`label` is relevant, borderline or none. `category` is policy, disruption or none.

### relevant, policy

A specific government trade measure, or a concrete development in one:

- by any country, in any direction, at any stage;
- specific means you can tell who imposes it, what kind of instrument it is, and which goods or which trading
  partners it covers.

It covers:

- tariffs and duties; import or export bans; quotas and licences; export controls;
- anti-dumping and countervailing duties; safeguards;
- trade deals and their negotiation;
- sanctions or embargoes that restrict trade in goods, and their waivers;
- de minimis, customs and rules-of-origin rules;
- trade-related subsidies and local-content rules.

Any stage counts:

- a threat or floated idea;
- a proposal or an investigation;
- a decision;
- the measure taking effect;
- a suspension, waiver, removal or court ruling.

Reactions to and effects of a named measure count too: firms hit by a tariff, prices moved by an export ban, a
government's response to another's tariff.

Examples:

- "US raises tariffs on Vietnamese furniture"
- "China halts rare-earth magnet exports"
- "EU opens anti-dumping probe into Chinese steel"
- "President threatens 50% tariff on European wine": the threat names a specific measure, so it is policy, at stage
  rumor
- "Farmers lose sales as retaliatory soybean tariffs bite"

### relevant, disruption

A named non-policy event that hits the physical or commercial flow of traded goods:

- attacks on ships, tankers, pipelines, refineries or ports;
- closures or congestion of ports, canals or shipping lanes;
- port, rail, logistics or factory strikes;
- disasters, fires, accidents or outages that stop production or transport of traded goods;
- shortages of traded inputs or commodities;
- a major producer halting output or exports;
- sharp commodity or freight price moves that the article explains by such an event.

Examples:

- "Houthis attack container ship in Red Sea"
- "Strike shuts Port of Montreal"
- "Drought cuts Brazil coffee crop, prices jump"
- "Refinery fire halts diesel exports"

### borderline

Trade-adjacent news with no specific measure and no named supply event.

- `category` is the category it would have if it were counted: policy or disruption.
- `borderline_type` is one of the four below.

| borderline_type | What | Example |
|---|---|---|
| `price_no_event` | Commodity, fuel or freight price moves, outlooks or forecasts with no named supply event or measure behind them | "Oil rises on war fears", with no named attack, closure or outage |
| `summit_visit_investment_no_measure` | Summits, state visits, leaders' calls, talks or investment announcements where no specific trade measure is announced, agreed or threatened | "Leaders meet to discuss trade ties" |
| `commentary_no_measure` | Opinion, analysis, explainers, forecasts, trade statistics, pledges and statements of intent that name no specific measure or event | "Minister vows to protect farmers"; "Analysts expect more tariffs"; "Exports rose 5% in September" |
| `other` | The article is genuinely ambiguous under these rules | |

Two boundaries matter most:

- A statement or threat that names a specific measure is relevant policy at stage rumor, not borderline.
- A summit that announces or agrees a specific measure, such as a tariff cut or a deal, is relevant policy.

### none

Everything else, with category none:

- general macro and markets news (inflation, interest rates, currencies, stocks, earnings), unless it is tied to a
  specific measure or supply event;
- purely domestic events;
- sports "trades";
- sanctions that only list people or firms;
- military news that hits no ship, port, pipeline, refinery or trade route;
- politics where trade is only mentioned in passing;
- pages that are not news articles.

Examples:

- "Fed holds rates steady"
- "Yankees trade pitcher"
- "EU sanctions 1,600 Russian individuals"

## 2. Fields for every article

| Field | Value |
|---|---|
| `text_ok` | true if the text shown is the article the title describes. false if there is no text, or the text is a paywall or cookie notice, an index page or another story. |
| `sectors` | Up to 3 product sectors most affected, from the 14 below. `[]` for none. |
| `note` | One short sentence: why this label. |

The 14 sectors:

| Sector | Covers |
|---|---|
| `agri_food` | Food, crops, livestock, fish, beverages |
| `energy_fuel` | Crude oil, refined fuels, natural gas, LNG, coal, electricity |
| `metals` | Steel, aluminium, copper, iron ore, scrap and other base metals |
| `critical_minerals` | Rare earths, lithium, cobalt, nickel, graphite, gallium, germanium, magnets |
| `chemicals_plastics` | Chemicals, plastics and resins, fertilisers, rubber |
| `electronics_semis` | Semiconductors, chips, chip tools, electronics, batteries, solar panels |
| `machinery` | Industrial machinery and equipment, aircraft and parts |
| `vehicles_parts` | Cars, trucks, EVs, auto parts |
| `textiles_apparel` | Textiles, clothing, footwear |
| `toys_consumer_goods` | Toys, household and consumer goods, small e-commerce parcels |
| `pharma_medical` | Medicines, active ingredients, medical devices |
| `wood_furniture` | Timber, lumber, furniture, paper |
| `all_goods` | Shipping lanes, ports, and measures on all goods |
| `other` | Another sector |

## 3. policy fields: only when label is relevant and category is policy

Describe the article's main measure.

| Field | Value |
|---|---|
| `implementers` | Who imposes or negotiates it: ISO 3166-1 alpha-2 codes (US, CN, GB for the United Kingdom, JP, AU, IN, ...), or EU for the European Union. At most 3. |
| `affected` | The countries whose goods or firms it targets: ISO codes or EU, at most 6. `["ALL"]` when it applies to every partner; `[]` when unclear. |
| `instrument` | One of the values below. |
| `direction` | restrictive (raises barriers or discriminates against foreign goods); liberalising (lowers barriers, waivers, deals that cut tariffs); mixed; unclear. |
| `stage` | rumor (threatened, floated, considered); proposal (formally proposed, under consultation, investigation opened, negotiation ongoing); passed (decided, signed, or announced with a future start date); in_force (already applying); suspended_or_lifted (waived, paused, delayed, removed or struck down); unknown. For a reaction to or effect of a measure, use the measure's stage. |
| `evidence` | What the article adds. signal: a concrete forward-looking step or threat. decision: a new official status (decided, signed, took effect, suspended). effect_report: what an applying measure is doing (prices, trade flows, firms hit). commentary: opinion or analysis with no new step. |
| `products` | The goods covered, in the article's words, at most 8 words; null if all goods. |
| `hs_codes` | HS chapters (2 digits) or headings (4 digits) of the goods, digits only, only when you are confident; `[]` otherwise. |
| `effective_date` | The date the measure takes or took effect, only if the text states it: YYYY-MM-DD, or YYYY-MM if only the month is given; null otherwise. Resolve relative dates such as "from Monday" against the date seen. |
| `measure_name` | The measure's name if it has one (e.g. "Section 232 steel tariffs"), at most 8 words; null otherwise. |
| `more_measures` | true if the article also reports other measures. |

`instrument` values:

| Value | Covers |
|---|---|
| `import_barrier` | Tariffs, import bans, quotas, licences, de minimis, customs rules |
| `export_barrier` | Export bans, taxes, quotas, export controls |
| `trade_defence` | Anti-dumping, countervailing duties, safeguards |
| `subsidy` | Trade-related subsidies |
| `localisation_requirement` | Local content, local procurement |
| `fdi_restriction` | Investment screening and limits |
| `export_promotion` | Export subsidies and credit |
| `sps_tbt` | Food safety, animal and plant health, technical standards, labelling |
| `trade_agreement` | A trade deal or its negotiation |
| `sanctions` | Trade sanctions and embargoes, and their waivers |
| `other` | Another trade measure |
| `unknown` | The kind of measure cannot be told |

## 4. disruption fields: only when label is relevant and category is disruption

| Field | Value |
|---|---|
| `disruption_type` | shipping_attack, route_or_port_closure, congestion_delay, strike, natural_disaster, accident_fire_outage, shortage, output_or_export_halt, other |
| `countries` | Where it happens: ISO alpha-2 codes, at most 4. `[]` for open sea. |
| `place` | The port, plant, field, waterway or region, at most 6 words; null if none is named. |
| `chokepoint` | hormuz, red_sea_bab_el_mandeb, suez, panama, malacca, black_sea, other (another strait or canal), none |
| `status` | threatened, ongoing, resolved, unknown |
<!-- labeller: end -->

## How this maps to the earlier labels

| This guideline | Title-only relevance labels (`layer1_eval/label.py`) | Jev's v2 category (layer 2) |
|---|---|---|
| relevant, policy | relevant, policy | policy |
| relevant, disruption | relevant, disruption | disruption |
| borderline, `price_no_event` | borderline, `fuel_price_no_event` (fuel only; widened here to all commodities and freight) | any |
| borderline, `summit_visit_investment_no_measure` | the same | any |
| borderline, `commentary_no_measure` | part of borderline `other` (new type here) | any |
| borderline, `other` | borderline `other` | any |
| none | none | none |

CLAUDE.md's step 3 calls the borderline class "macro-background". General macro news is none here.
