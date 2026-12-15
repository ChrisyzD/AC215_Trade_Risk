# Frontend App

React web app for Trade Risk Weekly (Vite, TypeScript, React Router), built to the product design in
[docs/archive/claude-design-prompt.md](../../docs/archive/claude-design-prompt.md): the Monday brief and the measure page
with their states, plus alerts, explore and the track record, in light and dark. It talks to
[api-service](../api-service/README.md) `/v2` over JSON.

| Route | Screen | States |
|---|---|---|
| `/` | News for your trade (`POST /v2/stories`, `components/News.tsx`): one card per event, opening on its supporting articles and its storyline, with other relevant news below (one card per storyline while the API serves no event grouping); then one line on the US duty cases that may relate to the trade, linking to `/brief`. Without a profile: onboarding, one box read as you type (Gemini via the API), the profile beside it with where each item came from, and at most two questions that change it | |
| `/brief` | The duty cases' Monday brief for the reader's goods (`POST /v2/brief`), as of the date chosen | one change (blue card), many changes (ranked, with tabs), quiet week, first week, nothing matches |
| `/measures/:id` | The measure page | active, news only (no number), settled in force or ended (said against happened) |
| `/alerts` | Alerts from the official record for the reader's goods (`POST /v2/official/alerts`): a first document, a new step, a start date set or changed, a CBP message; each with its document, how the measure meets their trade, and the news that followed. `?weeks=` 4, 12, 26 or 52. `?list=duty`: the duty cases' alerts (steps taken, 50% crossed, deadlines near, taking effect; each opens the measure on that Monday) | none raised; no record served |
| `/explore` | Two lists: the official record from 2025 on (the default, `GET /v2/official`, `components/Official.tsx`), and the duty cases to the end of 2024 (`?list=duty`): plain-language search with the reading shown back, filters by origin, HS and status | |
| `/track-record` | The rates on the measures page, replayed over the official record since January 2025 (`/v2/track-record/backtest`, `components/RatesBacktest.tsx`): by probability range how many came true, the Brier score beside three simple answers, where it is weak, how early, and measure by measure. Below it, the duty cases' backtest of 2020 to 2024 (`#duty-cases`): calibration of the main estimate, second opinion and baseline; by measure type; settled warnings. The live news forecasts (`/v2/track-record/news`) are not on the page until some have settled | |
| `/verify` | Check a report against the official record (`/v2/verify`, the verify agent of [PLAN_VERIFY.md](../../docs/official-verification/PLAN_VERIFY.md)): a link or the report's text; the steps of the check as they happen; the answer as one sheet: the verdict, each official measure with the record's own stage, dates and documents, the report's rate, start and stage beside the record's, and how it was checked. A run keeps its address (`?run=`); `?report=<id>` checks a report of the feed, and each card of the news about a US measure links there ("Check this report"). No profile needed | checking; official; reported only (with what would make it official, the count of history and the measures the check looked at); outside the record; not a US measure; nothing to check; not finished; failed (the paste box is offered); closed (no model, or the day's cap) |
| `/profile` | Correct goods, origins, role, market and the order date or lead time; clear followed or muted measures | |
| `/how` | How it works: one query taken apart (`POST /v2/explain`): what was read from the words, the trade as lanes, the shortlist, every call to the fine-tuned relevance model with its input and answer, and the result | |

**Time travel, for the duty cases only.** On the duty-case screens (`/brief`, `/measures/:id`, `/alerts?list=duty`,
`/explore?list=duty` and the duty cases' part of `/track-record`) `?as_of=YYYY-MM-DD`, set with the date picker under
the bar, replays the screen as known at the end of that day; links keep it. A yellow banner says when you are in the
past. Their data ends on 30 Dec 2024 (`data_ends` and `default_as_of` in `/v2/meta`; 2025 is sealed for the
evaluation), so that is their "today". The news (`/`), the official record (`/explore`, `/alerts`), the rates replayed
on `/track-record` and `/verify` are not dated: they show what the API serves now.

**The profile stays in the browser** (`localStorage`) and is sent with each request; the API stores nothing.
It keeps growing with use: "Follow this measure" and "Not relevant to me" on a measure page, and after three
unmatched measures opened under one HS heading, an offer to add it (`src/components/Learn.tsx`).

## Run it

Everything in Docker, from the repo root:

```bash
make app                                  # api-service + frontend-app, http://localhost:3000
docker compose run --rm dev-web           # tests (vitest + Testing Library), no host Node needed
docker compose run --rm dev-web npm run typecheck
```

nginx serves the build and proxies `/api/*` to `api-service:8000`, so the browser uses one origin and no API address
is baked in. `VITE_API_URL` (build argument) points the app at another API instead. The config is
`nginx.conf.template`, rendered when the container starts: nginx looks up the API's address on each request through
the container's DNS, so a recreated API container is found without restarting this one, and `API_UPSTREAM`
(environment, default `api-service:8000`) points it at another host and port.

Without Docker (Node 22): `make api` in one terminal, `make web` in another (it sets `VITE_API_URL=http://localhost:8000`).

In production the same nginx image (the Dockerfile's `prod` target) runs on GKE, proxying `/api` to the API's
Service: see [src/deployment/k8s](../deployment/k8s/README.md).

The checks CI runs, on the host from this folder (Node 22). Unset `VITE_API_URL` first: the tests expect the same-origin
`/api` and a build bakes the address in.

```bash
npm ci
npm test -- --run       # vitest once (without --run it watches)
npm run lint            # eslint
npm run typecheck       # tsc --noEmit
npm run coverage        # vitest with line coverage, as CI runs it
npm run e2e             # Playwright user flows in Chrome against the running app (`make app`); E2E_URL, default
                        # http://localhost:3000, points it elsewhere
```

## Layout

- `src/styles.css`: the design tokens as CSS variables (`.trw`, `.trw-dark`) and the components. One typeface, Geist,
  is bundled from `@fontsource-variable/geist` (imported in `src/main.tsx`), so the container needs no font CDN.
- `src/api.ts`, `src/types.ts`: the `/v2` client and its types. `src/state.tsx`: meta, as-of date, profile, theme.
- `src/components/`: shell (banner, header, as-of picker), step dots and ladder, measure rows, charts. Every chart has
  an `aria-label` and a "Show as table" equivalent; nothing relies on colour alone (main = thick line, second opinion
  = dotted, official = square, news = ring, expected = diamond).
- `src/pages/`: one file per screen.
- `tests/`: flow tests on fixtures recorded from the real API (`tests/fixtures/`, the worked example on 2 Jan, 17 Apr,
  4 Sep and 23 Oct 2023).

## Not in the data yet

The design has an "outside coverage" state for non-US measures seen only in the news; the API has no such measures
yet (news linking is checkpoint C3), so it is not built. Duty rates and trade values are not in the data: the page
says so in "How big".
