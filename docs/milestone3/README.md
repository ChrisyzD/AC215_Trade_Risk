# Milestone 3 evidence

## App mock-up

The wireframes of every screen and the first working skeleton, with screenshots: [app-mockup/](app-mockup/README.md).

## Screenshots

The API deployed on Cloud Run as the public service `trade-risk-api` (`src/api-service/deploy/gcp.sh build`, `deploy`, `public`; see [src/api-service/README.md](../../src/api-service/README.md#cloud-run)).

`curl https://trade-risk-api-462709302248.us-east4.run.app/health` from a laptop, with no credentials. The service answers `"status": "ok"`, the 30 events of the seed it serves (21 from the baseline run, 9 synthetic), and `"llm": "rules"` (Gemini is off on Cloud Run).

![curl against the Cloud Run URL: the API's health response](screenshots/cloud-run-api-curl.png)

## The Jev student (the ML workflow)

Experiment tracking with W&B, training on Vertex AI, the Vertex AI pipelines, the Model Registry, the student API on
Cloud Run and its monitoring: [student-model.md](student-model.md).
