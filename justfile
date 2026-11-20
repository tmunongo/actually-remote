default: check

check:
    uv run ruff check .
    uv run ruff format --check .
    uv run pyright
    uv run pytest

migrate:
    uv run remotefit db-upgrade

serve:
    uv run remotefit serve

# Development-only browser dependency; uses an isolated synthetic account/DB.
browser-check:
    uv run python scripts/browser_smoke.py

benchmark:
    uv run python scripts/benchmark_search.py
