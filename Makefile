.PHONY: up down test lint migrate seed-data eval kind-up

up:
	docker compose up -d --build --wait

down:
	docker compose down

test:
	uv run pytest
	cd apps/web && pnpm test

lint:
	uv run ruff check .
	uv run ruff format --check .
	cd apps/web && pnpm lint

# Stubs until their roadmap day lands.
migrate:
	uv run alembic -c apps/api/alembic.ini upgrade head

seed-data:
	docker compose run --rm generator python -m eval.generator --seed 42 --count 20 --out eval/datasets/synthetic-v1

eval:
	@echo "not yet: W1D7 (usage: make eval CONFIG=eval/configs/<name>.yaml)" && exit 1

kind-up:
	@echo "not yet: W5" && exit 1
