.PHONY: install check lint test bench demo serve mcp

install:
	uv sync --extra all

lint:
	uv run ruff check src tests

test:
	uv run pytest -q

bench:
	uv run tourniquet bench --responders noop,baseline

demo:
	uv run tourniquet demo

check: lint test
	uv run tourniquet runbooks lint
	uv run tourniquet bench --responders noop,baseline --out bench/results

serve:
	uv run tourniquet serve

mcp:
	uv run tourniquet mcp serve
