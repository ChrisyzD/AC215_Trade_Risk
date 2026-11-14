# Proposal: event-identity v1.1 and contracts v1.1 (NOT APPLIED)

Status: **section A resolved by Task 2C**: the scope defaults the user set on 2026-11-13 are applied in
`EVENT_IDENTITY_GUIDELINES_v1.1.md` (U1: entity sanctions in scope only with explicit trade restrictions; U2: military
blockades auxiliary unless tied to a trade-policy action; U3: state-owned-enterprise contracts not automatically
government events). **Section B stays a proposal**: the two fields remain in the `mention_flags.parquet` sidecar.
Original status: proposed, awaiting approval. `EVENT_IDENTITY_GUIDELINES_v1.md` and
`event_protocol/contracts.py` are unchanged. The Task 2B pipeline embeds the guideline v1 verbatim
(pinned by SHA-256) and stays v1-compatible. Fields that v1 lacks are written to a sidecar table.

## A. Guideline changes

| # | Topic | v1 text / default | Proposed v1.1 | Kind |
|---|---|---|---|---|
| A1 | M1 instruments | "a measure imposed, announced, ..." with no instrument list | List them explicitly, as extract-v2 does: tariffs and duties, export controls, import/export bans and quotas, sanctions that restrict trade, trade remedies, trade agreements and negotiation steps, trade-related laws, bills, lawsuits and rulings | clarification |
| A2 | Meetings (section 7, item 2) | no mention | A held or scheduled negotiation round on an **identifiable** agreement or measure is a mention (`negotiation_or_agreement`, planned or actual). Generic visits and talks without a named agreement are not | correction |
| A3 | Official statements (item 3) | mention if it is the news and the actor is a government | Only when the statement announces or formally decides a measure, or defends or rejects a **specific named** measure. General advocacy ("urges European preference") is no mention | correction |
| A4 | Batch agreements | not covered | Many agreements announced together without individual detail make one mention ("signed 20 agreements"). Make separate mentions only for agreements the text describes substantively | new rule |
| A5 | Market reactions (item 1) | annotate, RELATED | Unchanged for annotation; **excluded from the primary scoring scope** (filter on `development_type`) | scoring scope |
| A6 | Non-government agreements (item 5) | annotate, `non_government` | Unchanged for annotation; excluded from the primary scope (filter on `actor_type`) | scoring scope |
| A7 | Speculative (item 7) | annotate when M3 holds | Unchanged; speculative mentions are never SAME_EVENT positives for encoder training | training rule |

**Still unresolved (need your decision; v1 defaults stay in force until then):**

- **U1 (item 4).** Should entity or individual sanctions listings without a goods ban be in scope? v1 has no field that tells them apart from trade-restricting sanctions.
- **U2 (item 6).** Should military enforcement of a blockade or embargo be in scope?
- **U3.** Should commercial contracts of state-owned enterprises count as a government action (for example LNG procurement)?

## B. Contract changes (additive, nullable)

| Table | Field | Type | Meaning |
|---|---|---|---|
| `REFERENCE_MENTIONS` | `model_uncertain` | bool, nullable | The annotator was unsure the mention is valid under the guidelines, or unsure of its boundary |
| `REFERENCE_MENTIONS` | `model_note` | string, nullable | The annotator's one-sentence reason |

Why these are separate fields: `review_status = uncertain` belongs to **human** review. Mixing model and human
uncertainty in one field would make silver and verified labels indistinguishable.

How Task 2B handles them today:

- They are written to `mention_flags.parquet` (`event_reference/tables.py: MENTION_FLAGS`), keyed by `reference_mention_id`.
- Adopting v1.1 means moving these two columns. No re-annotation is needed.

## C. What approval changes in code

1. Add `EVENT_IDENTITY_GUIDELINES_v1.1.md`, a new file; v1 stays as it is.
2. Point `event_reference/config.py` `GUIDELINE` at the new file and its SHA-256. This changes the R1 and R2 fingerprints, so the next run is a new run.
3. If B is approved, add the two nullable fields to `contracts.REFERENCE_MENTIONS`. Coordinate this with the Task 3 session first, because the contracts are shared.
