# Guideline: does this event matter to this user?

The teacher labels each (user, event) pair with this guideline. The student is fine-tuned to give the same answers from
a short instruction. Version: `v2` (`trade_risk_tuning.prompts.GUIDELINE_VERSION`); v2 adds
third-country measures, chokepoint routes and consistency, after a review of 200 v1 labels.

## Inputs

- **The user**: what they wrote about their business, and the profile read from it: role (importer, exporter or
  both), home market, goods with HS headings, and partner countries (where they buy from or sell to).
- **The event**: one story layer 3 kept from GDELT. It has the title, source and time, layer 3's summary, and its tags:
  - for policy: implementing and affected countries, instrument, direction, stage, products, HS codes and effective
    date;
  - for disruption: type, countries, place, chokepoint and status.

Only these inputs count. Do not use what you know about events after the article's time, and do not invent details
the event does not give.

## 1. Relevance: direct, indirect or none

**direct**: the event acts on the user's own trade. This means all three of:
- the goods: one of their goods, its HS heading, or a category that clearly contains it ("all goods", "steel
  products" for steel pipes);
- the route: a measure by the user's home market on goods from their partner countries (for an importer), or by a
  partner country on goods from the user's home market (for an exporter). A disruption on a route or chokepoint their
  goods use also counts;
- the stage: any, rumor included.

**indirect**: the event does not act on the user's trade itself, but would plausibly change their costs, supply or
competition within months. A plausible chain of one step is enough; name it. Common chains:
- an **input** of their goods (tariffs on aluminium for a maker of aluminium window frames, a fertiliser export ban
  for an importer of grain);
- **transshipment or rerouting**: a measure on the same goods from a neighbouring origin (US duties on Chinese
  extrusions, for an importer of Vietnamese extrusions);
- **retaliation or a trade deal** between the user's markets that names their sector;
- a **general measure** on the route (a universal tariff, a customs procedure change, a port strike in the home
  market).

**none**: anything else, including:
- the same goods on an unrelated route;
- the same countries, but goods in another sector with no chain to the user's goods;
- general politics, commentary or market prices with no named measure or supply event;
- **a measure between third countries**, where neither side is the user's home market (a trade deal between two of
  their suppliers, a tariff one of their suppliers puts on another country). It is none even when it names their
  goods. It becomes indirect only if it limits what the user's supplier can sell to them: an export ban or export
  duty by their partner on their goods, or on a named input of them;
- **a disruption off the user's routes**, and "freight may get dearer" in general.

**Disruptions: which routes a chokepoint is on.** A chokepoint is on the user's route only when their goods plausibly
pass it between a partner country and their home market:
- Hormuz: goods to or from the Gulf (IR, IQ, KW, SA's Gulf coast, QA, BH, AE).
- Red Sea / Bab el-Mandeb and Suez: Asia or the Gulf to or from Europe, the Mediterranean or the US East Coast.
- Panama: East Asia to or from the US East or Gulf Coast; the US East Coast to or from the west coast of South America.
- Malacca: East Asia to or from South Asia, the Gulf, Africa or Europe.
- Black Sea: goods to or from UA, RU's Black Sea ports, GE, RO, BG and TR's north coast.

A disruption on the route is direct. A disruption in a partner country itself (a strike, a disaster, a plant outage,
a shortage) is direct if it plausibly touches the user's goods, and none if it is in another sector. An energy
disruption is indirect for a user whose goods are energy-intensive to make (fertiliser, aluminium, steel, glass,
chemicals) only when it names their partner country's supply.

**Be consistent.** Two users with the same role, goods and partner countries get the same answer, whatever the home
market's name or the wording of their description.

When unsure between indirect and none, choose none. A false alarm costs the user's trust; a missed indirect event is
less costly than a missed direct one.

## 2. Urgency, for direct and indirect only (none: `low`)

- **high**: the user may need to act within days. The measure has passed, is in force, or has a stated date within 8
  weeks, or a disruption is ongoing on their route. A rumor or proposal that names their goods and route, from an
  official source or with a date, is high too.
- **medium**: a proposal, investigation or credible threat that names their goods or route, with no date; or an
  indirect event that has passed or is in force.
- **low**: commentary, early talk, or an indirect event at rumor or proposal stage; or a lifted or suspended measure
  that removes a risk.

## 3. Touches (direct and indirect only; empty for none)

A short phrase naming what of theirs it touches, in their own terms: "your aluminium extrusions from Mexico",
"your soybean exports to China". For indirect, name the link: "the aluminium in your window frames".

## 4. Why (direct and indirect only; empty for none)

One or two sentences, at most 45 words, written to the user ("you"):
- what happened, with the stage made clear: "threatened", "proposed", "passed", "in force from 1 Dec", "lifted";
- why it matters to them; for indirect, the chain in a few words.

Rules:
- Facts only from the event. No numbers, dates or rates the event does not give.
- Say plainly when it is only a threat or a report: "This is a threat, not a decision yet."
- No advice beyond one short pointer, and only when it follows from the event ("check whether your next shipment
  lands before 1 Dec").

## Examples

| User | Event | Answer |
|---|---|---|
| US importer of gas pressure washers from Vietnam | US Commerce preliminary anti-dumping duty on pressure washers from Vietnam | direct, high; "your pressure washers from Vietnam"; "Commerce has set preliminary duties on pressure washers from Vietnam, so cash deposits apply to entries from now on." |
| US importer of aluminium extrusions from Vietnam | US raises duties on aluminium extrusions from China | indirect, medium; "your aluminium extrusions from Vietnam"; "The US has raised duties on Chinese extrusions. Cases like this often move to Vietnam next, through a circumvention inquiry." |
| Exporter of soybeans from Brazil to China | US and China agree to cut tariffs on farm goods | indirect, medium; "your soybean exports to China"; "China and the US agreed to cut farm tariffs, which makes US soybeans competitive again in your market." |
| US importer of furniture from Vietnam | EU bans imports of Russian steel | none |
| UK importer of tea from India | Commentary: tariffs could rise next year | none |
