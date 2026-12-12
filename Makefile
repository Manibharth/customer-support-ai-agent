SHELL := /bin/bash
PY := backend/.venv/bin/python

.PHONY: help setup seed start stop restart status palettes audit test test-backend test-frontend test-e2e test-integration build create-admin lock clean-data

help:
	@echo "make setup            Create venv, install deps, generate .env, pull Ollama models, migrate DB"
	@echo "make seed             Load clearly-labelled demo data + knowledge base"
	@echo "make start / stop     Start/stop backend (:8000) and frontend (:5173)"
	@echo "make test             Backend unit tests (mock LLM) + frontend unit tests + build"
	@echo "make test-integration Backend tests against the real local Ollama model"
	@echo "make test-e2e         Playwright end-to-end tests (requires make start)"
	@echo "make create-admin     Interactively create an administrator account"
	@echo "make palettes         Regenerate colour themes from scripts/generate_palettes.py (checks WCAG AA)"
	@echo "make audit            Rediscover every button/form and rewrite docs/button-audit.md"

setup:
	@bash scripts/setup.sh

seed:
	@$(PY) scripts/seed.py

start:
	@bash scripts/start.sh

stop:
	@bash scripts/stop.sh

restart: stop start

status:
	@curl -fsS http://127.0.0.1:8000/api/v1/ready | $(PY) -m json.tool || echo "backend not running"

test: test-backend test-frontend build

test-backend:
	cd backend && .venv/bin/python -m pytest -q -m "not ollama"

test-integration:
	cd backend && .venv/bin/python -m pytest -q -m ollama

test-frontend:
	cd frontend && npx vitest run

build:
	cd frontend && npx tsc --noEmit -p tsconfig.json && npx vite build

test-e2e:
	cd frontend && npx playwright test

palettes:
	python3 scripts/generate_palettes.py

audit:
	python3 scripts/button_audit.py

create-admin:
	@$(PY) scripts/create_admin.py

lock:
	$(PY) -m pip freeze --exclude-editable > backend/requirements.lock.txt

clean-data:
	@echo "This permanently deletes data/sqlite, data/chromadb and data/uploads."
	@read -p "Type 'delete' to continue: " ans && [ "$$ans" = "delete" ] && rm -rf data/sqlite/* data/chromadb/* data/uploads/* && echo "Data removed." || echo "Aborted."
