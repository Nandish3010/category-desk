UV ?= $(shell command -v uv 2>/dev/null || echo $(HOME)/.local/bin/uv)

.PHONY: setup dev test lint
setup:
	$(UV) sync
dev:
	$(UV) run uvicorn categorydesk.main:app --host 0.0.0.0 --port 8080 --reload
test:
	$(UV) run pytest -q
lint:
	$(UV) run ruff check .
