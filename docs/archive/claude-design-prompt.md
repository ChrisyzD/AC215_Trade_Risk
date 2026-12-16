# Trade Risk Weekly: design brief

This document describes the product we are building, who it is for, and what each part of it must do for its users. It does not prescribe layouts, components or visual style; those are yours to decide. Where it is specific, it is about *content and behaviour* rather than appearance.

---

## 1. The product in one paragraph

Trade Risk Weekly tells an importer, every Monday, which trade measures could raise the cost of the goods they buy, how likely each one is to be in force by the date that matters to them, and what to do about it. A "measure" is a tariff, an anti-dumping duty, an export ban, a quota: a government action that moves through a process before it bites. We follow each measure through official records and the news, and attach a probability that has a measurable track record. The promise to the user is simple: **no surprises at the border, and no false alarms that waste your week.**

## 2. Who it is for

**Primary user: the person who signs the purchase order.** A procurement or supply-chain manager at a small or mid-sized importer. Typically $5–200M a year in imports, a few countries of origin, a few dozen product lines. They are not a trade lawyer and not a data scientist. Trade policy is one worry among many: they spend minutes on it, not hours. Their questions are practical:
- Will my next order cost more when it lands?
- Should I pull orders forward, switch supplier, or wait?

**Secondary user: the trade-compliance specialist,** in-house or at a customs broker. They know the process and the vocabulary. They want the official documents, the exact stage and the deadlines, and they check our work.

The design must serve the first without talking down to the second. The first should get an answer in seconds; the second should reach the primary sources in one click.

**Context of use:** a weekly rhythm. A Monday email or notification leads into the app. A short session is the norm: what changed, does it matter to me, what do I do. An occasional deep dive happens when something is about to hit, or when a manager asks "how sure are we?". Mostly desktop at work; sometimes a phone, glancing at an alert.

## 3. What users come to do (jobs to be done)

1. **Tell me only what touches my business.** Filter the world down to my goods and my countries.
2. **Tell me what changed since last week,** and whether the change matters.
3. **Tell me how likely it is, by *my* date.** Not "within 8 weeks", but before my next order lands.
4. **Show me where it stands and what comes next.** Which step, which deadline, who decides.
5. **Help me decide what to do** and by when.
6. **Let me check the basis.** The official documents, the reporting, why the number is what it is, and how often numbers like it have been right.
7. **Let me look back.** What did you say a month ago, and were you right?

## 4. Concepts the design must make understandable

These are the ideas a user needs in their head to trust the product. The design should teach them through structure, not through explanation text.

- **Measure.** One government action, followed over months. It is built from many sources, official and news, and it is the unit the user sees, never a single article.
- **Process.** Measures move through steps that differ by type. Anti-dumping and countervailing duties (AD/CVD) in the US, for example:
  - a domestic industry files a petition;
  - the ITC makes a preliminary injury finding;
  - Commerce makes a preliminary finding on dumping or subsidy, and importers may start paying cash deposits from here;
  - Commerce makes a final finding;
  - the ITC makes a final finding;
  - the duty order takes effect.

  Many steps have statutory deadlines. Other measures, such as a presidential tariff, have no fixed process: they can jump from rumour to in force in days. The user should always see the process that applies, where the measure is in it, and what is next.
- **Probability by date.** For a measure and a date, the chance it is in force by then. The same model answers any date, so the natural question is the user's own date (their next order, their shipment's arrival), not a fixed horizon. The probability changes week by week as steps happen or deadlines approach; *why it moved* is as important as the number.
- **Probability is not impact.** A 20% chance of a 200% duty can matter more than a 90% chance of a 2% duty. Likelihood, magnitude (duty rate, affected value) and timing are separate dimensions and must not be collapsed into one "severity".
- **Evidence.** There are two kinds, and they differ in reliability:
  - **official records**, such as Federal Register notices: authoritative, but they come late;
  - **news**: early (it sometimes precedes the official record by days or weeks), but noisy.

  The user should always know which is which.
- **Point in time.** Everything is shown as it was known on a date. A user (or a skeptical manager) can replay the app as of any past date and see exactly what we said then, with no hindsight. Past warnings are later "settled" against what actually happened, and that record is public inside the app.
- **Track record.** We publish how our probabilities have performed: when we said 30%, how often it happened. This is the main reason a user should trust a number from us over a headline.
- **Two estimates can coexist.** Sometimes a main model and a challenger disagree. For example, the challenger knows Commerce's deadlines and the main model does not. When it helps the user, showing both, clearly ranked, is more honest than hiding one.

## 5. Design principles for this product

1. **Answer first, then explain.** Every surface leads with the answer to the user's question, in their terms. Evidence, method and history come after, one step away.
2. **The user's date, the user's goods.** Personalise the main number to the user's profile (their order date, their HS codes, their origins). Generic figures are secondary.
3. **Show the process, not a label.** "Stage: Proposal" tells the user nothing. Where it is in *this* process, and what comes next by when, tells them a lot.
4. **Calm by default, loud only when it matters.** Most weeks, most measures don't change. Reserve emphasis, colour and notifications for real changes: a step taken, a threshold crossed, a deadline near.
5. **Earn trust visibly.** Every number can be traced to its basis: the step and timing it reflects, the past cases it learned from, its track record. Official sources are distinguishable from news at a glance.
6. **Honest about time and uncertainty.** Never imply knowledge we did not have on the date shown. Uncertain means uncertain: ranges, second opinions and "not enough data" are legitimate states, not failures.
7. **Plain language over jargon,** with the precise term one tap away for the specialist ("ITC final determination").
8. **Dense but quiet.** This is a working tool used weekly. Favour scannable, information-rich layouts over decoration; avoid dashboard clutter.

## 6. Product surfaces and what each must carry

The surfaces below are the ones we believe the product needs. How they are laid out, merged or navigated is your call. For each we describe its purpose, the content it must make available, and the moments that matter.

### 6.1 Getting started (profile)
- **Purpose:** turn a sentence ("we import gas-powered pressure washers and engines from Vietnam and China into the US") into a profile in under a minute.
- **Content:**
  - what we understood: role, home market, origin countries, products as HS codes with plain names;
  - an easy way to correct each item;
  - the user's key dates: next order date or typical lead time.
- **Moment that matters:** the first brief appears immediately after, populated, so the user sees value at once.

### 6.2 The Monday brief (home)
- **Purpose:** in one screen, what changed this week for this business, and what to keep watching.
- **Content per measure:**
  - what it is, in one line;
  - which of the user's goods and origins it touches;
  - the probability by the user's date, and the change since last week;
  - where it stands in its process, and the next step with its timing;
  - one suggested action;
  - a clear path into the measure.
- **Groups:**
  - *new or changed*, ordered by what matters most to the user, not just by date;
  - *still watching* (unchanged);
  - *recently settled* (what happened to past warnings).
- **States:** a quiet week (nothing changed: say so with confidence; that is good news), the first week, many matches, no profile yet.

### 6.3 The measure page (the core of the product)
- **Purpose:** everything about one measure, for both the quick reader and the specialist.
- **It must answer, in this order of prominence:**
  1. Does it hit me? Goods, origins, side of trade.
  2. How likely by my date, and how has that moved?
  3. Where is it in the process; what is next and when?
  4. Why this number? The basis, in a form a non-expert can grasp:
     - how measures at this step have historically moved, week by week;
     - where this one sits on that curve;
     - how many comparable cases ended in force.
  5. What should I do?
  6. The evidence: official documents and news, each dated by when it became known, each linking to the source.
  7. History: what we said before and why it changed. Only the versions where something changed.
  8. How well-founded this is: the track record for this kind of measure, and any second opinion.
  9. Provenance, for the curious: how the page was assembled.
- **A time view** that relates the probability to the events that moved it (official steps, news, deadlines) and to the user's date is central here. It is the single best way to make the number believable.
- **States:**
  - **before anything official:** news only, early warning, possibly no probability yet;
  - **active**;
  - **settled:** in force or not, compared with what we predicted;
  - **outside coverage:** a measure we can see in the news but cannot model yet, for example a foreign country's measure. It is shown honestly, without a probability.

### 6.4 Alerts
- **Purpose:** interrupt the user only for changes that should change their plans.
- **Triggers:** a step taken, a probability threshold crossed, a deadline or effective date approaching, a measure taking effect.
- **Content:** what happened, what it means for the user's date, and what to do. Each alert leads into the measure page at that moment in time.

### 6.5 Explore
- **Purpose:** search and browse all measures, not just matched ones. Used by specialists and for "what about…?" questions.
- **Content:**
  - natural-language search, with the interpretation shown back to the user;
  - filters by country, product, measure type and stage;
  - the same compact measure summary used in the brief.

### 6.6 Track record
- **Purpose:** show that our numbers mean something.
- **Content:**
  - settled warnings, and how they turned out;
  - calibration (when we said X%, how often it happened), overall and by measure type;
  - comparison with a simple baseline;
  - honest notes where we are weak.
- This is also where a skeptical manager lands.

### 6.7 Time travel (cross-cutting)
- **Purpose:** the "as of" date that replays the whole app as it looked on a past date. It makes the product's honesty demonstrable.
- **Requirement:** it must be obvious when the user is viewing the past, and the future must stay hidden.

## 7. Trust and explanation: what we can show

The following material exists and can be surfaced wherever it helps:
- the official timeline of each measure, with links to every Federal Register document;
- the news articles linked to the measure: source, title, date first seen;
- the probability at every past week, and what changed it;
- the probability for any date the user picks, not only fixed horizons;
- the historical weekly pattern for the measure's current step (e.g. "orders in this phase take effect at about 4% a week in weeks 13–19, about 17% a week after week 20");
- base rates (e.g. "75 of 88 past cases that reached this step ended in force");
- a second estimate from a challenger model, when there is one;
- calibration tables from out-of-sample tests (2020–2024);
- settlement outcomes for past warnings.

What we do **not** have yet, so design for its absence: duty rates and affected trade value for most measures; GTA links; probabilities for non-US measures.

## 8. Voice and tone

- **Calm, specific and plain.** "Commerce confirmed dumping on 29 Aug. The ITC votes next, usually about 45 days later." Not "Risk elevated!".
- **Numbers carry their context.** "27% before your 15 Nov order", not "27%".
- **Admit uncertainty without hedging everything.** One clear caveat beats five vague ones.

## 9. Constraints

- **Platform:** web app in React and TypeScript, already in production as a skeleton (six screens: profile, brief, alerts, explorer, measure page, track record). A redesign may restructure them.
- **Interface:** English UI. Desktop first; the brief, alerts and the top of the measure page must work well on a phone.
- **Accessibility:** WCAG 2.1 AA. Charts must not rely on colour alone, and every chart needs a text or table equivalent.
- **Themes:** light and dark.
- **Visual language: start fresh.** The current skeleton's look (its fonts, colours, card grid, chips) is a placeholder built by engineers. Do not reuse or match it. We want a distinctive, premium product that a buyer would trust with money decisions, with its own type, colour, data-visualisation style and character.

## 10. What we would like back

- **First, two or three clearly different visual directions**, each shown on the top of the measure page. Each direction should have its own type, colour, chart style and mood, with a one-line rationale. We pick one before you go further.
- Then a design direction for the product as a whole, and high-fidelity designs of the **Monday brief** and the **measure page**, including their key states (§6.2, §6.3).
- The reusable pieces they share, and how the other surfaces would use them.
- Your reasoning on the main trade-offs. For example: how to show two estimates; how to present probability, timing and impact without collapsing them; how to make "as of" time travel understandable.
- If you produce code, React + TypeScript with design tokens as CSS variables is easiest for us to adopt.

---

## Appendix A: a real case to design with

Use it as realistic content; the numbers are real outputs of our system.

- **The measure:** US anti-dumping and countervailing duty investigations on gas-powered pressure washers from China and Vietnam. HS 8424.
- **The user:** a US importer from Vietnam, next order 15 Nov 2023. Viewed as of Monday 4 Sep 2023.
- **Official steps so far:**
  - 6 Jan: ITC opens the investigation.
  - 25 Jan: Commerce opens.
  - 17 Feb: ITC preliminary, affirmative.
  - 14 Mar and 18 May: Commerce postpones its preliminary, twice.
  - 5 Jun, 15 Jun and 3 Aug: Commerce preliminary, affirmative (several country and duty parts); cash deposits may apply from here.
  - 22 Jun: ITC final phase begins.
  - 29 Aug: Commerce final, affirmative.
  - Next step: the ITC final vote, typically about 45 days after Commerce's final.
- **News:** six articles. The first, a law firm's petition summary on 2 Jan, came four days before the first official notice. The rest followed in Jan–Feb and May. Nothing since May, so for this measure the official record carries the signal.
- **Probability:** in force by 15 Nov is **27%** (main model). The second opinion, which also reads Commerce's deadlines, gives **65%**. In force within 8 weeks: 18% (main) and 48% (second opinion).
- **Probability by date, seen from 4 Sep** (main / second opinion). The curve is S-shaped: flat until early October, then rising. Plot these points; do not interpolate straight lines between distant dates.

  | Date | Main | Second opinion |
  |---|---|---|
  | Every Monday to 25 Sep | 0% | 0% |
  | 2 Oct | 4% | 0% |
  | 9 Oct | 8% | 16% |
  | 16 Oct | 11% | 30% |
  | 23 Oct | 15% | 35% |
  | 30 Oct | 18% | 48% |
  | 6 Nov | 21% | 57% |
  | 13 Nov | 24% | 64% |
  | **15 Nov (the user's order)** | **27%** | **65%** |
  | 20 Nov | 36% | 67% |
  | 27 Nov | 45% | 69% |
  | 4 Dec | 53% | 73% |

- **How the 8-week figure moved** (main / second opinion): 0% / 0% every week from January to 31 Jul; 7 Aug 4% / 1%; 14 Aug 8% / 2%; 21 Aug 11% / 3%; 28 Aug 15% / 4%; 4 Sep 18% / 48%.
  - The main number rose in August with no official event: as weeks passed in the ITC final phase, the 8-week window began to reach week 13 and beyond, when ITC votes historically start ("time in this phase").
  - The second opinion jumped from 4% to 48% on 4 Sep because Commerce's final (29 Aug) starts the roughly 45-day clock to the ITC vote.
- **News, the six real items** (date · source · title):
  - 2 Jan · jdsupra.com (Husch Blackwell) · Petition Summary: Gas Powered Pressure Washers from China and Vietnam
  - 6 Jan · strtrade.com · AD/CV News: Nails, Pressure Washers, Rubber, Solar Cells, Sunset Reviews
  - 12 Jan · jdsupra.com (Clark Hill) · New Trade Case on Imports of Gas-Powered Pressure Washers from China and Vietnam
  - 31 Jan · mondaq.com · The United States To Send Survey Questionnaires To 14 Manufacturers And Exporters Of Powered Pressure Washers From Vietnam
  - 2 Feb · vietnamplus.vn · US initiates anti-dumping investigation on Vietnam's gas-powered pressure washers
  - 16 May · prnewswire.com · FNA Group Targets Unfair Competition in Gas-Powered Pressure Washer Market
- **Copy for the two estimates:** the gap shows how much Commerce's deadline information changes the estimate; the main number is the one with the published track record. Do not present the pair as a range.
- **Why:** learned from 99 past cases. At this step (ITC final phase) the weekly chance of taking effect is 0% in weeks 0–12, about 4% a week in weeks 13–19, and about 17% a week from week 20. This measure is in week 10. Of 88 past cases that reached this step, 75 ended in force.
- **Track record (out of sample, 2020–2024):**

  | We said | It happened |
  |---|---|
  | ≤ 2% | 0% |
  | 2–10% | 6% |
  | 10–20% | 24% |
  | 20–40% | 24% |
  | 40–60% | 43% |
  | > 60% | 64% |

- **What happened** (for the settled state only; invisible at 4 Sep): the ITC voted affirmative and the order took effect on 18 Oct 2023, before the user's order date. The 8-week figure after 4 Sep (main / second opinion): 11 Sep 21% / 57%; 18 Sep 24% / 63%; 25 Sep 36% / 66%; 2 Oct 43% / 68%; 9 Oct 49% / 67%; 16 Oct 55% / 65%. A warning's window ends 8 weeks after its date.

## Appendix B: lessons from the current skeleton

- A probability chart without events or dates of interest is not understood.
- A generic stage label ("Proposal") hides the process users care about.
- A severity derived from probability misleads.
- Long version tables of "no change" are noise.
- Mixing official documents, news and model updates in one undifferentiated list makes evidence hard to weigh.
- Pipeline vocabulary in the interface means nothing to users.
