"""Administrative use cases; route parameters never become SQL."""

from remotefit.store.admin import AdminStore


class AdminService:
    def __init__(self, store: AdminStore):
        self.store = store

    def health(self, user_id: int) -> dict:
        return self.store.health(user_id)

    def suppress(self, user_id: int, subject: str, subject_id: int, reason: str) -> bool:
        return self.store.suppress(user_id, subject, subject_id, reason)
