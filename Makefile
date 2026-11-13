# The commit the images are built from; the processor stamps it into every manifest (code_version)
GIT_SHA ?= $(shell git rev-parse --short=7 HEAD 2>/dev/null || echo dev)
export GIT_SHA
LOG_DIR := logs
# bash for pipefail, so `make run` fails when a step fails
SHELL := /bin/bash

.PHONY: help run status test down clean api web seed app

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

test:  ## unit tests for every service, in each service's own environment
	cd src/data-collector && uv run pytest -q --ignore=tests/test_gcs_integration.py
	cd src/data-processor && uv run pytest -q
	cd src/api-service && uv run pytest -q
	cd src/model-training && uv run pytest -q
	cd src/ml-workflow && uv run pytest -q
	cd src/model-deploy && uv run pytest -q
	cd src/frontend-app && npm test -- --run

api:  ## run the API locally on :8000 (docs at /docs)
	cd src/api-service && uv run api

web:  ## run the web app locally on :3000 (needs the API; Node 22)
	cd src/frontend-app && npm install --no-audit --no-fund && npm run dev

seed:  ## rebuild the API's demo seed from the local baseline run
	cd src/api-service && uv run python scripts/build_seed.py

app:  ## build and run the API and web app in Docker (profile "app")
	docker compose --profile app up --build api-service frontend-app

down:  ## stop containers, keep data
	docker compose down

clean:  ## stop containers and delete the database volumes (data/ on disk is kept)
	docker compose down -v
