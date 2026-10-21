# Frontend App

React web app for Trade Risk Weekly (Vite, TypeScript, React Router). It talks to [api-service](../api-service/README.md) over JSON and shows six screens:

| Route | Screen | Needs a profile |
|---|---|---|
| `/profile` | Describe the business, check the parsed countries and HS codes, confirm | no |
| `/brief` | The Monday brief: new or changed events, then still watching | yes |
| `/alerts` | Serious state changes of matched events | yes |
| `/explorer` | All events, natural-language search and filters (kept in the URL) | no |
| `/events/:id` | Stage, probability by version, version history, evidence timeline | no |
| `/report-card` | How settled warnings turned out, calibration against a baseline | no |

The as-of date in the top bar replays every screen as it looked on that date. The profile id is kept in `localStorage`; the profile itself lives in the API's memory, so restarting the API asks you to set it up again.

## Run it

Needs Node 22 (`nvm use` reads `.nvmrc`) and the API on port 8000.

```bash
cd src/frontend-app
npm install
npm run dev          # http://localhost:3000
npm test -- --run    # vitest + Testing Library
npm run build        # type-check, then build to dist/
```

`VITE_API_URL` sets the API address (default `http://localhost:8000`). It is read at build time, so the Docker image takes it as a build argument:

```bash
docker compose --profile app up --build api-service frontend-app   # from the repo root
```

## Layout

- `src/api.ts`: typed fetch client. `src/types.ts` mirrors the API's Pydantic models.
- `src/context.tsx`: vocabulary, as-of date and current profile, shared by every page.
- `src/pages/`: one file per screen. `src/components/`: event cards, stage ladder, probability bar, charts.
- `tests/`: component and flow tests with a stubbed `fetch`; no API needed.
