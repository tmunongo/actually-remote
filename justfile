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

# Offline scope/verdict metrics and personalized 10k search performance.
evaluate:
    uv run remotefit report --output docs/eligibility-evaluation.json

benchmark-eligibility:
    uv run python scripts/benchmark_eligibility.py

# P5 verification uses only synthetic data; Docker/Kamal stay local.
restore-drill:
    uv run python scripts/restore_drill.py

load-check:
    uv run python scripts/load_check.py

deploy-check:
    uv run python scripts/check_deploy.py

container-check:
    docker build -t actually-remote:local .
    uv run python scripts/container_smoke.py
