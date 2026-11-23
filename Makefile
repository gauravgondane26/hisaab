.PHONY: up down test lint migrate seed-data eval usage plot types kind-up kind-smoke kind-kill-test kind-down demo-k8s

# GIT_SHA is what queued eval runs record (eval-worker): run `make up` again after committing.
up:
	GIT_SHA=$$(git rev-parse HEAD)$$(git diff --quiet HEAD || echo -dirty) docker compose up -d --build --wait

down:
	docker compose down

test:
	uv run pytest
	cd apps/web && pnpm test

lint:
	uv run ruff check .
	uv run ruff format --check .
	cd apps/web && pnpm lint

migrate:
	uv run alembic -c apps/api/alembic.ini upgrade head

seed-data:
	docker compose run --rm generator python -m eval.generator --seed 42 --count 20 --out eval/datasets/synthetic-v1
	docker compose run --rm generator python -m eval.generator --seed 7 --count 12 --layouts bordered --out eval/datasets/synthetic-heldout
	docker compose run --rm generator python -m eval.generator --seed 101 --count 20 --layouts classic,modern,compact,bordered --noise scan --out eval/datasets/synthetic-scan
	docker compose run --rm generator python -m eval.generator --seed 202 --count 20 --layouts classic,modern,compact,bordered --noise heavy --out eval/datasets/synthetic-heavy
	docker compose run --rm generator python -m eval.generator --seed 303 --count 20 --layouts classic,modern,compact,bordered --noise scan --out eval/datasets/synthetic-scan-heldout
	docker compose run --rm generator python -m eval.generator --seed 404 --count 20 --layouts classic,modern,compact,bordered --noise heavy --out eval/datasets/synthetic-heavy-heldout

# Runs in the worker image (Tesseract) against the compose stack; records the git SHA,
# suffixed -dirty when there are uncommitted changes. Source is bind-mounted (see the eval
# service in docker-compose.yml); --build keeps the image's dependencies and Tesseract current.
eval:
	@test -n "$(CONFIG)" || (echo "usage: make eval CONFIG=eval/configs/<name>.yaml [DATASET=<folder>]" && exit 1)
	GIT_SHA=$$(git rev-parse HEAD)$$(git diff --quiet HEAD || echo -dirty) docker compose run --build --rm eval python -m eval.runner run --config $(CONFIG) $(if $(DATASET),--dataset $(DATASET))

# One UTC day of LLM spend from our ledger, per model, to hold against the provider's usage
# dashboard (decision 008). DATE=YYYY-MM-DD, default today (UTC).
usage:
	docker compose run --rm eval python -m hisaab_worker.usage $(if $(DATE),--date $(DATE))

# Cost per document vs accuracy, latest run per config and dataset (W2D14).
plot:
	docker compose run --rm -T eval python -m eval.plot > docs/cost-vs-accuracy.svg

# TS types for apps/web from the API's OpenAPI document (Pydantic schemas are the source).
types:
	uv run python -m hisaab_api.openapi > apps/web/src/api/openapi.json
	cd apps/web && pnpm types

# Local Kubernetes (W5): kind cluster "hisaab", local overlay, UI on http://localhost:8090.
kind-up:
	bash deploy/kind/up.sh

# Uploads one synthetic invoice through the cluster and waits for it (one cheap-tier call).
kind-smoke:
	bash deploy/kind/smoke.sh

# Kills a worker pod mid-job (KILL=force|graceful) and checks each document finished exactly once.
kind-kill-test:
	KILL=$(or $(KILL),force) bash deploy/kind/kill-test.sh

kind-down:
	kind delete cluster --name hisaab

# Gate 2: 50 uploads, KEDA scale-up, one worker SIGKILLed mid-job, every document exactly once.
# Needs `make kind-up`. Spends model money (checked against the cluster's daily cap first).
demo-k8s:
	bash deploy/kind/demo.sh
