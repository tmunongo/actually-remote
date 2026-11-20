from sqlalchemy import Engine

from remotefit.store.health import expected_revision, ready


class HealthService:
    def __init__(self, engine: Engine):
        self.engine, self.expected = engine, expected_revision()

    def ready(self) -> bool:
        return ready(self.engine, self.expected)
