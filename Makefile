.PHONY: setup test lint infra-lint synthetic synthetic-demo
setup:
	python3 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
test:
	. .venv/bin/activate && pytest -q
lint:
	. .venv/bin/activate && ruff check backend scripts
infra-lint:
	. .venv/bin/activate && cfn-lint infra/template-api.yaml
synthetic:
	. .venv/bin/activate && python scripts/generate_synthetic.py
synthetic-demo: synthetic
	. .venv/bin/activate && PYTHONPATH=backend python scripts/run_synthetic_demo.py
