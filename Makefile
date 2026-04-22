.PHONY: sync install-browser test check

sync:
	uv sync --extra dev

install-browser:
	uv run playwright install chromium

test:
	uv run pytest

check: sync test

