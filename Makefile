# The commit the images are built from; the processor stamps it into every manifest (code_version)
GIT_SHA ?= $(shell git rev-parse --short=7 HEAD 2>/dev/null || echo dev)
export GIT_SHA
LOG_DIR := logs
# bash for pipefail, so `make run` fails when a step fails
SHELL := /bin/bash

.PHONY: help run query status test down clean

help:  ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-8s %s\n", $$1, $$2}'

run:  ## build images and run the whole pipeline once; log saved to logs/
	@mkdir -p $(LOG_DIR)
	set -o pipefail; docker compose --ansi never up --build --attach-dependencies --exit-code-from rag-query rag-query 2>&1 \
		| tee $(LOG_DIR)/pipeline-$$(date -u +%Y%m%dT%H%M%SZ).log

query:  ## ask the indexed snapshot a question: make query Q="tariffs on steel"
	docker compose run --rm --no-deps rag-query "$(Q)"

status:  ## containers, exit codes, and the snapshots on disk
	docker compose ps -a
	@ls -1 $${PIPELINE_DATA_DIR:-data}/processed 2>/dev/null || echo "no snapshots yet"

test:  ## unit tests for every service, in each service's own uv environment
	cd src/data-collector && uv run pytest -q --ignore=tests/test_gcs_integration.py
	cd src/data-processor && uv run pytest -q

down:  ## stop containers, keep data
	docker compose down

clean:  ## stop containers and delete the database volumes (data/ on disk is kept)
	docker compose down -v
