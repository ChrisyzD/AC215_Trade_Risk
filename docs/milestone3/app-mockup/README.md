# App mock-up and skeleton

Milestone 3 deliverable: a wireframe of the Trade Risk Weekly app, plus a minimal working skeleton that shows the UI talking to the backend.

- **Wireframes:** [wireframes.html](wireframes.html). Open it in a browser. It covers every screen with numbered notes, and marks each feature as built in the skeleton or planned.
- **Working skeleton:** [src/api-service](../../../src/api-service/README.md) (FastAPI) and [src/frontend-app](../../../src/frontend-app/README.md) (React). Screenshots of it running are in [screenshots/](screenshots/).

## What users see

The unit shown to users is an **event**: one policy measure, built from many news stories over time. Users never see a list of articles. Each event has a stage (rumor, proposal, passed, in force), a probability of being in force within 8 weeks, a severity, an impact channel, a suggested action, and its evidence.

| Screen | Route | Who | Shows |
|---|---|---|---|
| Profile setup | `/profile` | personal | Plain-language description, parsed into role, home market, partner countries and HS-4 codes that the user checks and confirms |
| Weekly brief | `/brief` | personal | Events matching the profile, split into *new this week or changed* and *still watching* |
| Alerts | `/alerts` | personal | Serious state changes of matched events only |
| Event explorer | `/explorer` | public | All events, with natural-language search and filters |
| Event page | `/events/:id` | public | Probability by version, version history, evidence timeline, GTA link, settlement |
| Report card | `/report-card` | public | How past warnings turned out by market and instrument: hit rate, notice given, calibration against a baseline |

## User flows

1. **First visit.** Describe the business in a sentence. The API parses it with Gemini, or a keyword parser if no key is set. The user edits countries and HS codes, then confirms. The app opens that week's brief.
2. **Monday.** Open the brief. Changed events show what moved since last week, such as a stage advancing from passed to in force. Each card has one rule-based suggested action. Open an event to see why the probability is what it is.
3. **Alert.** A matched event advances or reverts a stage, nears its effective date, crosses 50%, or first appears already passed. Severity alone never alerts. The alert links to the event page.
4. **Checking our record.** Anyone can open the report card to see whether past probabilities were honest before trusting new ones.

The as-of date in the top bar replays every screen as it looked on that date, which is the point-in-time rule made visible.

## How the UI talks to the backend

The browser calls the API over JSON (CORS, `VITE_API_URL`). Full parameters are in the [API README](../../../src/api-service/README.md#endpoints).

| Screen | Calls |
|---|---|
| Every page | `GET /meta/vocab` once, for labels, dropdowns and the default as-of date |
| Profile setup | `POST /profiles/parse`, then `POST /profiles` or `PATCH /profiles/{id}` |
| Weekly brief | `GET /profiles/{id}/brief?as_of=` |
| Alerts | `GET /profiles/{id}/alerts?as_of=&since=` |
| Event explorer | `POST /events/search` turns words into filters; `GET /events?...` lists events |
| Event page | `GET /events/{id}?as_of=` |
| Report card | `GET /report-card?as_of=` |

## Built now, and planned

| Built in the skeleton | Planned |
|---|---|
| All six screens, wired to the API | Accounts, and profiles stored in Postgres (now in API memory) |
| Gemini profile parsing and search, with a keyword fallback | Email delivery of the brief, instant alert delivery |
| Matching, brief, alert triggers, rule-based actions | Events built by the main pipeline (aggregation, calibration) |
| Point-in-time `as_of` on every read | Semantic event search with embeddings |
| Report card computation and calibration chart | Real settlement against GTA and WTO ePing at +8 and +12 weeks |

## Demo data

The API serves a committed seed built from the 2026-10-18 baseline run: 25 baseline alerts grouped into 21 events. Each event's latest version and all its sources are real model output. Earlier versions are synthetic, so the brief and alerts have history to show. The report card uses 9 synthetic settled events, because GTA settlement labels are not collected yet. Every synthetic part is flagged in the data and labelled "Demo data" in the UI. Details: [seed/README.md](../../../src/api-service/seed/README.md).

## Run it

```bash
make api    # terminal 1: API on http://localhost:8000
make web    # terminal 2: app on http://localhost:3000 (Node 22)
```

Or with Docker: `make app`.
