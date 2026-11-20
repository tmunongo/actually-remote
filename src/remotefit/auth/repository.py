"""Credential bootstrap is isolated here; all post-login operations require user_id.

Token redemption and session creation share a short write transaction. Credential
lookups are the necessary pre-identity exception to personal-data scoping.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import Engine, delete, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from remotefit.auth.models import AuthSession, User
from remotefit.store.models import audit_log, login_tokens, profiles, sessions, users


def instant() -> str:
    return datetime.now(UTC).isoformat()


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def normalize_email(email: str) -> str:
    try:
        return str(TypeAdapter(EmailStr).validate_python(email.strip())).casefold()
    except ValidationError:
        raise ValueError("Enter a valid email address") from None


class AuthStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    def issue(self, email: str) -> str:
        raw = secrets.token_urlsafe(32)
        with self.engine.begin() as conn:
            conn.execute(
                insert(login_tokens).values(
                    token_hash=digest(raw),
                    email=email,
                    created_at=instant(),
                    expires_at=(datetime.now(UTC) + timedelta(minutes=15)).isoformat(),
                )
            )
            # Login requests cannot be associated with an account until proof of
            # email ownership. Never put the address or token into audit metadata.
            conn.execute(insert(audit_log).values(action="login_requested", at=instant()))
        return raw

    def redeem(
        self, raw: str, user_agent: str, old_session: str | None = None
    ) -> tuple[str, AuthSession] | None:
        with self.engine.begin() as conn:
            email = conn.execute(
                update(login_tokens)
                .where(
                    login_tokens.c.token_hash == digest(raw),
                    login_tokens.c.used_at.is_(None),
                    login_tokens.c.expires_at > instant(),
                )
                .values(used_at=instant())
                .returning(login_tokens.c.email)
            ).scalar_one_or_none()
            if email is None:
                return None
            conn.execute(
                sqlite_insert(users)
                .values(email=email, created_at=instant())
                .on_conflict_do_nothing()
            )
            user = conn.execute(select(users).where(users.c.email == email)).mappings().one()
            if user["status"] != "active":
                return None
            user_id = user["id"]
            conn.execute(
                update(users)
                .where(users.c.id == user_id)
                .values(
                    email_verified_at=user["email_verified_at"] or instant(),
                    last_login_at=instant(),
                )
            )
            conn.execute(
                sqlite_insert(profiles)
                .values(user_id=user_id, updated_at=instant(), default_min_label="restricted")
                .on_conflict_do_nothing()
            )
            if old_session:
                conn.execute(delete(sessions).where(sessions.c.id_hash == digest(old_session)))
            session_raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            conn.execute(
                insert(sessions).values(
                    id_hash=digest(session_raw),
                    user_id=user_id,
                    csrf_token=csrf,
                    created_at=instant(),
                    last_seen_at=instant(),
                    expires_at=(datetime.now(UTC) + timedelta(days=30)).isoformat(),
                    user_agent=user_agent[:200],
                )
            )
            conn.execute(
                insert(audit_log).values(user_id=user_id, action="login_succeeded", at=instant())
            )
            return session_raw, AuthSession(
                User(id=user_id, email=email, is_admin=bool(user["is_admin"])),
                digest(session_raw),
                csrf,
            )

    def resolve(self, raw: str) -> AuthSession | None:
        if len(raw) != 43:
            return None
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    select(sessions, users.c.email, users.c.is_admin)
                    .join(users)
                    .where(
                        sessions.c.id_hash == digest(raw),
                        sessions.c.expires_at > instant(),
                        users.c.status == "active",
                    )
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            return None
        # Sliding expiry with bounded write frequency, while checking every request.
        if row["last_seen_at"] < (datetime.now(UTC) - timedelta(minutes=5)).isoformat():
            with self.engine.begin() as conn:
                conn.execute(
                    update(sessions)
                    .where(sessions.c.id_hash == digest(raw), sessions.c.user_id == row["user_id"])
                    .values(
                        last_seen_at=instant(),
                        expires_at=(datetime.now(UTC) + timedelta(days=30)).isoformat(),
                    )
                )
        return AuthSession(
            User(id=row["user_id"], email=row["email"], is_admin=bool(row["is_admin"])),
            row["id_hash"],
            row["csrf_token"],
        )

    def revoke(self, user_id: int, session_hash: str | None = None) -> None:
        with self.engine.begin() as conn:
            condition = [sessions.c.user_id == user_id]
            if session_hash:
                condition.append(sessions.c.id_hash == session_hash)
            conn.execute(delete(sessions).where(*condition))
            conn.execute(
                insert(audit_log).values(user_id=user_id, action="sessions_revoked", at=instant())
            )

    def create_admin(self, email: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                sqlite_insert(users)
                .values(email=normalize_email(email), is_admin=1, created_at=instant())
                .on_conflict_do_update(index_elements=["email"], set_={"is_admin": 1})
            )
            user_id = conn.execute(
                select(users.c.id).where(users.c.email == normalize_email(email))
            ).scalar_one()
            conn.execute(
                insert(audit_log).values(user_id=user_id, action="admin_created", at=instant())
            )

    def dev_login(self, email: str) -> tuple[str, AuthSession]:
        normalized = normalize_email(email)
        result = self.redeem(self.issue(normalized), "development autologin")
        if result is None:
            raise ValueError("Development account is disabled")
        return result

    def purge_expired(self) -> None:
        with self.engine.begin() as conn:
            conn.execute(delete(sessions).where(sessions.c.expires_at <= instant()))
            conn.execute(
                delete(login_tokens).where(
                    (login_tokens.c.expires_at <= instant()) | login_tokens.c.used_at.is_not(None)
                )
            )
