# Event Identity Guidelines v1 (`event-identity-v1`)

Status: **v1 draft, frozen for Task 2 piloting**. Items marked _(provisional)_ follow the defaults below until the
open decisions in section 7 are approved; changing them creates v2.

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
  announces or formally decides a measure.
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
- **L5 Negotiation rounds** are separate events (each round, each concluded text, each signature). Statements that talks
  are "going well", with no concrete step, are no mention.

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
| Meeting without outcome | Leaders of A and B meet and "discuss trade ties" | (none) | no mention (M1/L5); _(provisional)_, see section 7 |
| Meeting with outcome | Ministers sign an MoU on LNG supply at the meeting | Another outlet reports the MoU signing | SAME_EVENT |
| Historical background | "... since the 2018 Section 301 tariffs ..." in an article about something else | (none) | no mention (M2) |
| Market reaction, no new policy | "Oil prices rose after the deal" | (none) | no mention (M6) |
| Business reaction attributed to a measure | Exporters report order cancellations after the tariff cut, reported as news | The tariff cut | RELATED_EVENT; `development_type = market_or_business_reaction` _(provisional)_ |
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

## 7. Open decisions (need approval; defaults apply until then)

These are the scope questions from the Phase 3B extraction report. The reference annotator records
`development_type` and `actor_type` on every mention, so each decision can be applied later as a **scoring filter**
without re-annotating.

1. Market or business reactions to a measure: default **annotate** as `market_or_business_reaction`, RELATED to the
   measure, never SAME_EVENT.
2. Summits, visits and meetings without a concrete outcome: default **no mention**.
3. Official statements defending or rejecting a measure: default **mention** (`official_statement`) only when it is the
   article's news and comes from a government actor.
4. Entity or individual sanctions listings without a goods ban: default **annotate** (`policy_action`), so a
   policy-only scope can drop them later.
5. Non-governmental agreements (chambers, industry bodies): default **annotate** with `actor_type = non_government`.
6. Military enforcement of a blockade or embargo: default **annotate** as `enforcement`.
7. Speculative mentions: default **annotate when M3 holds**, modality `speculative`.
8. Granularity: **one event per development** (L1–L5), not one per measure. The historical weak labels use one per
   measure, which is one more reason they are not identity labels.
