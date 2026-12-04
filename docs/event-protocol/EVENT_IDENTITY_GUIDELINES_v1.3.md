# Event Identity Guidelines v1.3 (`event-identity-v1.3`)

> **DRAFT for review (2026-12-02), not yet frozen.** v1.3 is v1.2 **verbatim** (sections 1-8, below the marker line)
> plus **section 9 (Disruption events)**. v1.2 stays unchanged and is still the only guideline of Policy x Policy pairs:
> their prompts, cache keys and annotations do not change. v1.3 is used only for requests in which the anchor or a
> candidate is a Disruption mention. Once approved, its SHA-256 is pinned in `event_identity/config.py`
> (`GUIDELINE_DISRUPTION`) before any Disruption label is requested.

<!-- v1.2 verbatim starts below -->
Status: **v1.2, frozen for the identity reference v2 (2026-11-30)**. It is v1.1 plus section 8 (decision-level identity,
approved by the project's reviewer), which takes precedence over sections 3, 4 and 5 where they differ. The mentions are
fixed inputs in this reference: rules about creating mentions (M-rules) serve only to judge whether a mention is valid.
v1 and v1.1 stay unchanged.

Audience: the independent reference annotator (a strong LLM) and human adjudicators. Keep each decision traceable to a
rule number below.

## 1. Units

- **Article**: one news article, given as title, source, crawl time, page date and cleaned text split into chunks
  (`C0`, `C1`, ...). An article contains **0 to N** event mentions. Zero is a valid answer.
- **Event mention**: one place in one article that reports **one concrete trade-policy or trade-relations
  development**: one decision, action or substantive development, by one actor (or one agreement between parties), at
  one time. It is supported by at least one cited chunk.
- **Reference event**: the set of mentions, across articles, that refer to the same underlying development.
- **The clustering unit is the mention, not the article.** Two mentions in the same article can belong to different
  events; two articles can share one event.

## 2. When to create a mention (M-rules)

- **M1 Concrete development.** Create a mention for a development the article reports as news: a measure imposed,
  announced, proposed, investigated, taking effect, modified, suspended, waived, withdrawn or struck down; a trade
  agreement or a concrete negotiation step; a trade-related law, bill, lawsuit or ruling; an official statement that
  announces or formally decides a measure. Trade measures include tariffs and duties, export controls, import or
  export bans and quotas, sanctions that explicitly restrict trade, trade remedies (anti-dumping, countervailing
  duties, safeguards) and trade agreements.
- **M2 Background is not a mention.** A development mentioned only in passing as context or history ("after last
  year's tariffs ...") does not create a mention. If the article covers it substantively as part of its news, it does
  (principle 4).
- **M3 Speculation is not automatically a mention.** Rumours, "could", "is weighing", forecasts, analyst views and
  conditional threats create a mention **only** when the speculation itself is the article's news and is attributed to
  a party able to act. Then mark modality `speculative`. Otherwise there is no mention.
- **M4 One decision, one mention.** Several components decided together are **one** mention (several tariff rates in one
  notification, several product lists in one agreement). Separate decisions, separate actors or separate times are
  **separate** mentions (principle 6).
- **M5 Evidence.** Every mention cites the chunk(s) that state it and gives one short verbatim quote. A mention you cannot
  support from the text does not exist. Do not use outside knowledge.
- **M6 Not events.** The publication of the article itself; pure opinion or analysis with no concrete action; general
  trends.
- **M7 Duplicates do not copy labels.** Annotate each article on its own, even when another article has the same or
  nearly the same text. A copy may be truncated, may add a paragraph with a second event, or may omit one (principle 7).
- **M8 Statements.** An official statement is a mention only when it announces or formally decides a measure, or
  defends or rejects a specific, named measure. General advocacy ("urges European preference") is not a mention.
- **M9 Batches of agreements.** Many agreements announced together without individual detail are one mention
  ("signed 20 agreements"); an agreement the article describes substantively is its own mention.

Each mention records: a one-sentence description (who did what, to or with whom, on what goods or scope, with the
figures stated); `is_primary`; `modality` (`actual`, `announced`, `planned`, `speculative`, as in the extraction
schema); `development_type` and `actor_type` (section 7); `event_date` only if the text supports it, with `date_status`;
supporting chunk ids and a quote.

## 3. Relation labels between two mentions

Decide in this order. The first test that applies gives the label.

| Step | Label | Test |
|---|---|---|
| 0 | **UNCERTAIN** | One of the mentions is not clearly a valid mention, or the text does not give enough detail (actor, action, object or time) to apply steps 1–2, or the reports conflict and the conflict decides the answer. |
| 1 | **SAME_EVENT** | Same **actor(s)** + same **action** (same stage, see rule L1) + same **object or scope** + same **occurrence** (the same decision or development, not a repetition). Differences in wording, outlet, quotes, rounding, level of detail or publication date do not matter. |
| 2 | **RELATED_EVENT** | Not the same, but on the **same concrete thread**: the same named measure, agreement, negotiation, case or dispute, at a different stage, a different time, by a counterpart (retaliation, response) or as a modification. |
| 3 | **SAME_TOPIC** | No concrete shared thread, only a shared theme: countries, sector, commodity, instrument type ("tariffs"), or a broad policy area (principle 3). |
| 4 | **UNRELATED** | Nothing meaningful in common. |

**Sharing countries, industries, commodities or themes never establishes SAME_EVENT** (principle 3). **Sharing a
weak historical event id never establishes anything**: those ids are not shown to annotators.

## 4. Lifecycle rules (L-rules)

- **L1 Each stage is its own event.** threatened/floated → proposed/introduced → investigated → formally decided or
  announced → takes effect → modified → suspended/waived/withdrawn/struck down. Different stages of one measure are
  **RELATED_EVENT** (principle 2).
- **L2 Announcement that names its effective date** is one event (the announcement). The later entry into force is a
  separate RELATED event **only** when an article reports it as a new development ("took effect today"). An article
  that merely repeats the effective date is a SAME_EVENT mention of the announcement.
- **L3 Repeated reporting** of the same decision days later, as the news, is SAME_EVENT. As background only, it is no
  mention (M2).
- **L4 Modifications** (rate change, new exemptions, extended scope, delay) are new events, RELATED to the original.
- **L5 Negotiation rounds** are separate events (each round, each concluded text, each signature). A held or
  scheduled round on an identifiable agreement or measure is a mention (`negotiation_or_agreement`, planned or
  actual). Statements that talks are "going well", and visits or meetings without a named agreement or outcome, are
  no mention.

## 5. Worked examples

| Case | Mention A | Mention B | Label |
|---|---|---|---|
| Proposal vs enactment | Senators introduce a bill imposing tariffs on buyers of Russian oil | The bill is signed into law | RELATED_EVENT (L1) |
| Same proposal, two outlets | Outlet 1: six senators send a letter urging the administration to reverse the Russian diesel deal | Outlet 2: Sen. X joins a bipartisan letter opposing the diesel deal | SAME_EVENT |
| Deal vs opposition to it | The US agrees to import Russian diesel | Senators demand the deal be reversed | RELATED_EVENT (different actor and action) |
| Announcement vs implementation | Country A announces a 25% steel tariff effective 1 November | (1 Nov) Country A's steel tariff takes effect | RELATED_EVENT (L2) |
| Recap of an announcement | Country A announces a 25% steel tariff effective 1 November | Next-day article: "A will levy 25% on steel from November" | SAME_EVENT (L2, L3) |
| New vs modified tariff | US imposes a 10% tariff on product X | US raises the tariff on X to 25% | RELATED_EVENT (L4) |
| Negotiation update vs agreement | Fourth round of A–B FTA talks held in Delhi | A and B sign the FTA | RELATED_EVENT (L5) |
| Agreement, two outlets | "A and B sign the FTA" | "A–B trade pact signed on Tuesday" | SAME_EVENT |
| Meeting without outcome | Leaders of A and B meet and "discuss trade ties" | (none) | no mention (M1/L5); (section 7: out of scope) |
| Meeting with outcome | Ministers sign an MoU on LNG supply at the meeting | Another outlet reports the MoU signing | SAME_EVENT |
| Historical background | "... since the 2018 Section 301 tariffs ..." in an article about something else | (none) | no mention (M2) |
| Market reaction, no new policy | "Oil prices rose after the deal" | (none) | no mention (M6) |
| Business reaction attributed to a measure | Exporters report order cancellations after the tariff cut, reported as news | The tariff cut | RELATED_EVENT; `development_type = market_or_business_reaction` (auxiliary, section 7) |
| Multiple actions in one article | EU imposes duties on Chinese EVs | China opens an anti-dumping probe into EU pork (same article) | two mentions; RELATED_EVENT (retaliation in one dispute) |
| Components of one decision | India revises export duties on diesel, petrol and ATF in one notification | (same article) | one mention (M4) |
| Same topic only | US tariff on Canadian lumber | US tariff on Mexican tomatoes | SAME_TOPIC |
| Conflicting figures | Outlet 1: A imposes a 25% duty (same actor, product, day) | Outlet 2: A imposes a 20% duty | SAME_EVENT if everything else matches and the text gives no sign of two decisions; note `conflicting_figures`; otherwise UNCERTAIN |
| Correction | A report is corrected ("an earlier version misstated the rate") | The original report | the correction is not a new mention; the event keeps the corrected facts |
| Ambiguous date | "A announced curbs on rare-earth exports" (no date) | "A announced rare-earth export curbs on 9 October" | SAME_EVENT if actor, action and object match and nothing suggests two announcements; UNCERTAIN if A has made several such announcements |

## 6. Uncertainty (principle 8)

- Never force a decision. Use **UNCERTAIN** for a pair, `review_status = uncertain` for a mention, and
  `status = unresolved` for a cluster assignment.
- Dates: never infer a date from metadata; leave `event_date` null and set `date_status = not_stated`. If the text gives
  two dates for one development, use `conflicting`.
- Every UNCERTAIN decision carries a one-line reason. UNCERTAIN items are scored separately (EVALUATION_PROTOCOL_v1.md)
  and are never dropped silently.

## 7. Scope decisions (v1.1, Task 2C)

Every mention keeps `development_type`, `actor_type`, `modality`, evidence and uncertainty. **Out of scope** means no
mention; **auxiliary** means annotate it, outside the primary policy-event score.

| Case | Decision | How to annotate |
|---|---|---|
| Concrete trade-policy decisions and actions; substantive negotiation developments | in scope (primary) | `policy_action`, `legal_action` or `negotiation_or_agreement` |
| Generic political statements; diplomatic meetings without an outcome | out of scope | no mention (M8, L5) |
| Market or business reactions; purely commercial agreements | auxiliary | `market_or_business_reaction` (reactions) or `other` with `actor_type = non_government` (commercial agreements) |
| Entity or individual sanctions | in scope when they impose explicit trade restrictions (export, import or transaction bans on goods or services); otherwise out of scope | `policy_action` |
| Military blockades and their enforcement | auxiliary, unless the article ties them to a concrete trade-policy action (then that action is the mention) | `enforcement` |
| Contracts of state-owned enterprises | not automatically a government policy event: auxiliary unless the article reports a government decision behind them (then that decision is the mention) | `other`, `actor_type = mixed` |
| Speculative developments | annotate when M3 holds; keep `modality = speculative` | never used as SAME_EVENT training positives |
| Proposal, enactment, implementation, modification | separate developments (L1-L4), never merged automatically | RELATED_EVENT between them |

**Primary policy-event scope (for scoring):** `development_type` in {`policy_action`, `legal_action`,
`negotiation_or_agreement`, `official_statement`} and `actor_type` in {`government`, `mixed`}. Every other mention
is auxiliary. Granularity: one event per development (L1-L5), not one per measure; the historical weak labels use
one per measure, which is one more reason they are not identity labels.

Near-duplicate articles are not automatically the same event: each article is annotated on its own (M7) and each
pair of mentions is judged (section 3).

## 8. Decision-level identity (v1.2)

- **D1 Unit.** The unit of identity is one real-world policy decision or action: one institution (or one agreement
  between parties) doing one thing at one stage. Reports of the same action are the same event whatever their wording, level
  of detail, outlet or date.
- **D2 Same institution, same decision: SAME_EVENT.** Also when one report gives only a part (one rate, one product list,
  one deadline) and another gives the whole of that one decision. The institution is the body the text names; a report that
  names only the country or government refers to the body that took that decision when action, object and time match.
- **D3 Different institutions, different decisions: RELATED_EVENT**, even when they are parts of one package announced together.
  Measures of different legal instruments taken by different bodies on one day are different events.
- **D4 Different substantive decisions of one institution** (different measures with their own object, not parts of one
  notice or order) are RELATED_EVENT when they share a thread.
- **D5 Stages.** Considering, announcing, approving, implementing, extending, suspending and reversing a measure are not
  the same event merely because they concern one measure. An announcement that already contains the decision and its
  effective date is one event (L2).
- **D6 Packages.** A package or joint announcement is an event of its own only when the text reports a distinct action, such
  as formally signing or approving the agreement. There is no automatic umbrella event. A mention that only sums up a
  package is compared by the **main decision its description and evidence state**:
  - the same main decision by the same institution: SAME_EVENT with the mention of that decision;
  - two summaries of the same announcement by the same actor: SAME_EVENT with each other;
  - no single main decision in the text: RELATED_EVENT to the parts, not UNCERTAIN.
- **D7 Event is not storyline.** Events of one negotiation, dispute or package belong to one storyline. That never makes them
  one event.
- **D8 Statements.** Several statements by one person on the state of one negotiation are the same event only when they
  are reported from the same occasion (same speech, interview or post). Otherwise RELATED_EVENT.

| Case | Mention A | Mention B | Label |
|---|---|---|---|
| Part and whole of one decision | The ministry raises duties on 40 products | The ministry raises duties on 40 products, among them tiles to 30% | SAME_EVENT (D2) |
| One day, two bodies | The customs office delays a port levy | The cabinet extends a tariff freeze | RELATED_EVENT (D3) |
| Summary with a main decision | Country A extends its tariff freeze and other relief | The cabinet of A extends the tariff freeze to March | SAME_EVENT (D6, main decision) |
| Summary without one | Country A announces broad trade relief | The customs office of A delays a port levy | RELATED_EVENT (D6) |
| Two summaries | A announces broad trade relief during the talks | A unveils a wide easing of its trade measures amid the talks | SAME_EVENT (D6) |
| Extension | A freezes a tariff until June | A extends the freeze until December | RELATED_EVENT (D5) |
| Signing | A and B sign the pact | A's parliament approves the pact | RELATED_EVENT (D5, D6) |


## 9. Disruption events (v1.3 addendum)

Applies to mentions with `event_type = disruption` (extractor `extract-disruption-v1`; ids `<article>:dNN`). Sections 3 (the
relation labels and their order), 4 (L1 stages are separate events) and 6 (uncertainty) apply unchanged, read with these
rules. Sections 1, 2 (M-rules) and 8 (decision-level identity) are about policy decisions: for a disruption mention use
this section instead.

- **X1 Unit.** One disruption event is one incident: one disruption at one place or asset (or one connected set of attacks,
  closures or outages reported as a single incident) at one time, as the extractor defines a mention. Reports of the same
  incident are the same event whatever their wording, outlet, level of detail or date.
- **X2 SAME_EVENT test.** Same **incident** = same kind of disruption (type) + same place, asset, ship, route or producer
  the texts name + same occurrence (the same attack, closure, strike action, outage, shortage episode), within a time window
  the texts support. Different counts, figures, wording or detail of the same incident do not separate events (conflicting
  figures: see section 5, note `conflicting_figures`). A report that gives only a part (one ship of several, one terminal
  of several hit by one storm) and a report that gives the whole incident are SAME_EVENT when the texts name them as one
  incident.
- **X3 Stages are separate events (L1).** An attack and a later closure of the route, a strike and its end, an outage and the
  restart, a threat and the actual disruption, a shortage and the later easing are different events on one thread:
  RELATED_EVENT. Continued reporting of an ongoing disruption as news is SAME_EVENT (L3); an ongoing disruption that the
  texts report as a new development (a second attack, an extended closure, a new strike action) is a new event.
- **X4 Same place or topic is not enough.** Sharing a port, strait, country, commodity or disruption type never makes SAME_EVENT
  (principle 3). Two incidents at one place at different times, or two strikes at one port by different groups, are
  RELATED_EVENT when they share a concrete thread (the same dispute, the same campaign of attacks) and SAME_TOPIC otherwise.
- **X5 Dates.** The event date comes from the text only. Mentions without a date are compared on the other fields; the
  `first seen` date of the article alone never separates or joins incidents. UNCERTAIN only when place and type match and the
  texts do not say whether it is one incident or two.
- **X6 Modality.** A threatened or planned disruption (`announced`, `planned`, `speculative`) is a different event from the
  disruption itself (X3). Two mentions of the same threat by the same party are SAME_EVENT.
- **X7 Policy and Disruption mentions.** A policy mention and a disruption mention are never SAME_EVENT: a government
  measure is not a disruption, even when one caused the other. A policy mention that responds to a disruption (an export ban
  after a shortage), or a disruption that follows a measure (port delays after a customs change), is RELATED_EVENT when the
  text states the link, SAME_TOPIC when only the commodity, place or country is shared, and UNRELATED otherwise. If a pair
  looks like one event of the wrong type, that is a defect of one mention: label UNCERTAIN with that reason, never SAME_EVENT.
- **X8 Validity.** A disruption mention is INVALID when its evidence does not support the incident as described, or it
  reports no concrete incident (a price move without a supply event, risk commentary, a government measure, background).

| Case | Mention A | Mention B | Label |
|---|---|---|---|
| Same attack, two outlets | Houthi missile hits a tanker in the Red Sea on Tuesday | A tanker is struck by a missile off Yemen, owners confirm | SAME_EVENT (X2) |
| Attack, then closure | A container ship is attacked in the Red Sea | The carrier suspends Red Sea transits | RELATED_EVENT (X3) |
| Strike and its end | Dock workers at Port X strike | The Port X strike ends after a deal | RELATED_EVENT (X3) |
| Same port, different incidents | Fire at Terminal 1 of Port X | A crane collapses at Terminal 4 of Port X | SAME_TOPIC (X4) |
| Threat vs actual | The union threatens a rail strike from Monday | The rail strike begins | RELATED_EVENT (X3, X6) |
| Part and whole | Two ships hit in one drone attack | Drone attack hits two ships and a tug near the port | SAME_EVENT (X2) |
| Shortage and export ban | Diesel shortage hits country A | A bans diesel exports | RELATED_EVENT (X7) |
| Wrong-type pair | Country A bans diesel exports (policy mention) | Country A halts diesel exports (labelled disruption) | UNCERTAIN, reason: type conflict (X7) |
