.PHONY: setup test lint
setup:
	python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
test:
	. .venv/bin/activate && pytest -q
lint:
	. .venv/bin/activate && ruff check backend
