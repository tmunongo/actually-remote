from datetime import UTC, datetime


def instant() -> str:
    return datetime.now(UTC).isoformat()
