"""Bounded public search reuse. Authenticated results and all details bypass it."""

import hashlib
import json
import threading
import time
from collections import OrderedDict

from sqlalchemy import Engine, select

from remotefit.domain.audience import Audience
from remotefit.domain.search import SearchParams
from remotefit.store.models import catalog_revision
from remotefit.store.search import SearchIndex


class PublicSearchCache:
    def __init__(
        self, index: SearchIndex, engine: Engine, *, ttl: float = 10, max_bytes: int = 16777216
    ):
        self.index, self.engine = index, engine
        self.ttl, self.max_bytes = ttl, max_bytes
        self.entries = OrderedDict()
        self.bytes = 0
        self.revision = None
        self.lock = threading.Lock()

    def search(
        self,
        query: SearchParams,
        *,
        user_id: int | None,
        after=None,
        audience: Audience | None = None,
    ) -> dict:
        if user_id is not None:
            return self.index.search(query, user_id=user_id, after=after, audience=audience)
        context = audience.model_dump(mode="json") if audience else None
        if context:
            context["authorized_countries"] = sorted(context["authorized_countries"])
            context["accepted_hiring_modes"] = sorted(context["accepted_hiring_modes"])
        key = hashlib.sha256(
            json.dumps(
                [query.model_dump(exclude={"selected"}), after, context], sort_keys=True
            ).encode()
        ).hexdigest()
        with self.lock:
            # Read inside the cache lock: a request waiting behind a slow miss
            # must not reuse a revision read before a takedown was committed.
            with self.engine.connect() as conn:
                revision = conn.execute(
                    select(catalog_revision.c.value).where(catalog_revision.c.id == 1)
                ).scalar_one()
            if revision != self.revision:
                self.entries.clear()
                self.bytes = 0
                self.revision = revision
            now = time.monotonic()
            if key in self.entries:
                created, size, result = self.entries.pop(key)
                self.bytes -= size
                if now - created < self.ttl:
                    self.entries[key] = (created, size, result)
                    self.bytes += size
                    return result
            result = self.index.search(query, user_id=None, after=after, audience=audience)
            size = len(json.dumps(result).encode())
            if size <= self.max_bytes:
                while self.entries and (
                    self.bytes + size > self.max_bytes or len(self.entries) >= 128
                ):
                    _, (_, old_size, _) = self.entries.popitem(last=False)
                    self.bytes -= old_size
                self.entries[key] = (now, size, result)
                self.bytes += size
            return result

    def detail(self, job_id: int, *, user_id: int | None, audience: Audience | None = None):
        return self.index.detail(job_id, user_id=user_id, audience=audience)
