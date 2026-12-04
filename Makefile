# The commit the images are built from; the processor stamps it into every manifest (code_version)
GIT_SHA ?= $(shell git rev-parse --short=7 HEAD 2>/dev/null || echo dev)
export GIT_SHA
LOG_DIR := logs
# bash for pipefail, so `make run` fails when a step fails
SHELL := /bin/bash

.PHONY: help run status test test-docker registry train down clean api web seed app app-data live

help:  ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-8s %s\n", $$1, $$2}'

run:  ## build images and run the whole pipeline once; log saved to logs/
	@mkdir -p $(LOG_DIR)
	set -o pipefail; docker compose --ansi never up --build --attach-dependencies --exit-code-from data-processor-layer3 data-processor-layer3 2>&1 \
		| tee $(LOG_DIR)/pipeline-$$(date -u +%Y%m%dT%H%M%SZ).log

status:  ## containers, exit codes, and the processed days on disk
	docker compose ps -a
	@echo "layer 1:"; ls -1 $${PIPELINE_DATA_DIR:-data}/processed/layer1 2>/dev/null || echo "no processed days yet"
	@echo "layer 2:"; ls -1 $${PIPELINE_DATA_DIR:-data}/processed/layer2 2>/dev/null | grep -E '^[0-9]{8}$$' || echo "no processed days yet"
	@echo "layer 3:"; ls -1 $${PIPELINE_DATA_DIR:-data}/processed/layer3 2>/dev/null | grep -E '^[0-9]{8}$$' || echo "no processed days yet"

test:  ## unit and integration tests for every service, in each service's own environment (the services CI runs)
	cd src/data-collector && uv run pytest -q --ignore=tests/test_gcs_integration.py
	cd src/data-processor && uv run --group events pytest -q
	cd src/event-extractor && uv run pytest -q
	cd src/event-clustering && uv run pytest -q
	cd src/api-service && uv run pytest -q
	cd src/rag-baseline && uv run pytest -q
	cd src/measure-registry && uv run pytest -q
	cd src/forecaster && uv run pytest -q
	cd src/model-training && uv run pytest -q
	cd src/model-deploy && uv run pytest -q
	cd src/ml-workflow && uv run pytest -q
	cd src/relevance-tuner && uv run pytest -q
	cd src/frontend-app && npm test -- --run
	@echo "event-clustering-model (Linux/Docker only): src/event-clustering-model/docker-shell.sh --build python -m pytest -q"

test-docker:  ## the Python suites inside their dev containers (no host Python needed)
	docker compose --profile dev build dev-collector dev-processor dev-registry dev-forecaster dev-web
	docker compose run --rm dev-collector pytest -q --ignore=tests/test_gcs_integration.py
	docker compose run --rm dev-processor pytest -q
	docker compose run --rm dev-registry pytest -q
	docker compose run --rm dev-forecaster pytest -q
	docker compose run --rm dev-web
	docker compose run --rm dev-web npm run typecheck
	src/event-clustering-model/docker-shell.sh --build python -m pytest -q -p no:cacheprovider

registry:  ## fetch the Federal Register (skips years on disk) and rebuild the measure registry, in Docker
	docker compose --profile model run --build --rm measure-registry fetch-fr
	docker compose --profile model run --rm measure-registry build

train:  ## train path (a) on development and score it on validation, in Docker (WANDB=online to log to W&B)
	docker compose --profile model run --build --rm forecaster-train train-path-a $(if $(WANDB),--wandb $(WANDB))

api:  ## run the API locally on :8000 (docs at /docs)
	cd src/api-service && uv run api

web:  ## run the web app locally on :3000 against the API on :8000 (Node 22)
	cd src/frontend-app && npm install --no-audit --no-fund && VITE_API_URL=http://localhost:8000 npm run dev

seed:  ## rebuild the API's demo seed from the local baseline run
	cd src/api-service && uv run python scripts/build_seed.py

app:  ## build and run the API and web app in Docker (profile "app"): http://localhost:3000
	docker compose --profile app up --build api-service frontend-app

live:  ## the app plus the live path (each new batch in data/clean/gkg reaches the page; needs TYPESAFE_API_KEY and gcloud ADC), the hourly official record and the daily forecasts
	docker compose --profile app --profile live up --build api-service frontend-app processor-live official-live forecast-live

app-data:  ## rebuild the app's data (seed/measures.json.gz) from the AD/CVD registry and the hazard models, in Docker
	docker compose --profile model run --build --rm forecaster-export

down:  ## stop containers, keep data
	docker compose down

clean:  ## stop containers and delete the database volumes (data/ on disk is kept)
	docker compose down -v
