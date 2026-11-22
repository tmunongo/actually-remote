"""One local owner, retaining historical ownership foreign keys without login."""

from threading import Lock

from sqlalchemy import Engine, insert, select

from remotefit.auth.models import User
from remotefit.store.clock import instant
from remotefit.store.models import profiles, users


class LocalWorkspace:
    def __init__(self, engine: Engine):
        self.engine = engine
        self._owner: User | None = None
        self._lock = Lock()

    def owner(self) -> User:
        with self._lock:
            if self._owner is not None:
                return self._owner
            with self.engine.begin() as conn:
                owners = conn.execute(select(users.c.id).order_by(users.c.id)).scalars().all()
                if len(owners) > 1:
                    raise ValueError("Multiple legacy accounts: export the desired workspace first")
                if owners:
                    owner_id = owners[0]
                else:
                    owner_id = conn.execute(
                        insert(users)
                        .values(email="local@localhost.invalid", created_at=instant())
                        .returning(users.c.id)
                    ).scalar_one()
                from sqlalchemy.dialects.sqlite import insert as upsert

                conn.execute(
                    upsert(profiles)
                    .values(user_id=owner_id, updated_at=instant(), default_min_label="restricted")
                    .on_conflict_do_nothing()
                )
            self._owner = User(id=owner_id, email="", is_admin=False)
            return self._owner
