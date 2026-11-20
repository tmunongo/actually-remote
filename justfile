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
