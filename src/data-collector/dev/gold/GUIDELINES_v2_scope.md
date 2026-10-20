# Gold v2: trade relevance for everyone (importers, exporters, buyers, inventory planners)

The product is no longer only for US importers. Anyone who buys, sells, ships or stocks goods across borders asks a question ("I make toys, my ABS plastic comes from China and Vietnam — what are the risks?") and gets a report. The database must therefore keep every story that could matter to SOME cross-border trade, and tag it so the right stories can be matched to each user later.

Judge each item on its own. Use the title, URL words, source, places, organisations and date. No web search. If unsure, make the best call and set confidence low.

## Fields

### `trade_relevant` (true/false)
True when the story could plausibly change the cost, timing, legality or availability of goods or commodities traded across borders, for anyone in the world. It must fall in one of the two categories below.

### `category`
- `policy` — a specific government trade-policy measure or a concrete development in one, by ANY country, in ANY direction: tariffs and duties, import or export bans, quotas, licences, export controls, anti-dumping and countervailing duties, safeguards, trade deals and negotiations, trade-related sanctions and their waivers, de minimis, customs and rules-of-origin rules, trade-related subsidies or local-content rules. Reactions to and effects of a named measure count.
- `disruption` — a non-policy event that affects the physical or commercial flow of traded goods:
  - port, canal or shipping-lane closures or congestion; attacks on shipping; logistics, port, rail or factory strikes;
  - natural disasters, fires or accidents that hit production or transport of traded goods;
  - shortages of traded inputs or commodities;
  - sharp commodity or freight price moves explained by a supply event;
  - a major producer halting output or exports of a traded good.
- `none` — everything else. This includes general macro and markets (inflation, interest rates, stock moves, company earnings) unless tied to a specific supply event or trade measure; purely domestic events; sports "trades"; sanctions that only list people or firms without restricting goods; politics where trade is only mentioned in passing.

`trade_relevant` is true if and only if `category` is not `none`.

### `origin_countries`
Up to 4 ISO-2 codes for where the affected goods come from, or where the disruption happens (e.g. ["CN","VN"]). Use [] if none.

### `destination_countries`
Up to 4 ISO-2 codes for where the affected goods are going, ["ANY"] if worldwide, or [] if unknown.

### `products`
Up to 3 of these sectors: `agri_food`, `energy_fuel`, `metals`, `critical_minerals`, `chemicals_plastics`, `electronics_semis`, `machinery`, `vehicles_parts`, `textiles_apparel`, `toys_consumer_goods`, `pharma_medical`, `wood_furniture`, `all_goods` (for shipping lanes, ports and broad tariffs), `other`. Use [] if none.

### `affected_side`
Who is hurt or helped first: `importers`, `exporters`, `both` or `unclear`. Use `none` if not relevant.

### `confidence`
`high`, `medium` or `low`, about `trade_relevant`.

### `note`
One short English sentence. Required when `trade_relevant` is true or `confidence` is not high.

## Examples
- "US raises tariffs on Vietnamese furniture" → policy; origin VN; destination US; wood_furniture; importers.
- "China halts rare-earth magnet exports" → policy; origin CN; destination ANY; critical_minerals; importers.
- "Houthis attack container ship in Red Sea" → disruption; origin []; destination ANY; all_goods; both.
- "Strike shuts Port of Montreal" → disruption; origin CA; destination ANY; all_goods; both.
- "Drought cuts Brazil coffee crop, prices jump" → disruption; origin BR; destination ANY; agri_food; importers.
- "Fed holds rates steady" → none.
- "Yankees trade pitcher" → none.
- "EU sanctions 1,600 Russian individuals" → none (listings only).

## Output
JSONL, one line per input item, same `id`. Keys exactly: `id, trade_relevant, category, origin_countries, destination_countries, products, affected_side, confidence, note`.
