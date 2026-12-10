UV ?= /Users/NS/.local/bin/uv

.PHONY: setup dev test lint
setup:
	$(UV) sync
dev:
	$(UV) run uvicorn categorydesk.main:app --host 0.0.0.0 --port 8080 --reload
test:
	$(UV) run pytest -q
lint:
	$(UV) run ruff check .
