"""Structured operational events with an allowlist: never serialize exceptions or URLs."""

import json
import logging
from datetime import UTC, datetime


class SafeFormatter(logging.Formatter):
    def format(self, record):
        event = record.getMessage() if record.name.startswith("remotefit") else "runtime_event"
        data = {
            "at": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": event,
        }
        for key in (
            "error_type",
            "request_id",
            "route",
            "method",
            "status",
            "elapsed_ms",
            "stage",
            "provider_status",
        ):
            if hasattr(record, key):
                data[key] = getattr(record, key)
        return json.dumps(data, sort_keys=True)


def configure() -> None:
    logger = logging.getLogger("remotefit")
    if not any(isinstance(handler.formatter, SafeFormatter) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(SafeFormatter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
