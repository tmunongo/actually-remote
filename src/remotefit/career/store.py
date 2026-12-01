"""Career persistence, optimistic editing and local credential encryption."""

import base64
import json
import os
from pathlib import Path
from threading import Lock

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import make_url

from remotefit.career.models import CareerProfile, Provider, WritingSettings
from remotefit.store.models import career_profiles, writing_settings

KEY_COLUMNS = {
    Provider.GEMINI: writing_settings.c.key_ciphertext,
    Provider.GROQ: writing_settings.c.groq_key_ciphertext,
    Provider.LM_STUDIO: writing_settings.c.lm_studio_key_ciphertext,
}


class Conflict(ValueError):
    pass


class CareerStore:
    def __init__(self, engine: Engine):
        self.engine = engine
        database = make_url(str(engine.url)).database
        self.key_path = (
            Path(database if database and database != ":memory:" else "data/local.db")
            .resolve()
            .parent
            / ".credentials.key"
        )
        self.lock = Lock()

    def get(self, owner: int) -> tuple[CareerProfile, int, dict | None]:
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(career_profiles).where(career_profiles.c.user_id == owner))
                .mappings()
                .one_or_none()
            )
        if row is None:
            return CareerProfile(), 0, None
        return (
            CareerProfile.model_validate_json(row["data_json"]),
            row["revision"],
            json.loads(row["pending_json"]) if row["pending_json"] else None,
        )

    def stage(self, owner: int, proposal: dict) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                insert(career_profiles)
                .values(user_id=owner, revision=1, pending_json=json.dumps(proposal))
                .on_conflict_do_update(
                    index_elements=["user_id"],
                    set_={
                        "pending_json": json.dumps(proposal),
                        "revision": career_profiles.c.revision + 1,
                    },
                )
            )

    def save(
        self, owner: int, profile: CareerProfile, expected: int, *, accept_import: bool = False
    ) -> None:
        with self.engine.begin() as conn:
            conn.execute(insert(career_profiles).values(user_id=owner).on_conflict_do_nothing())
            values = {"data_json": profile.model_dump_json(), "revision": expected + 1}
            if accept_import:
                pending = conn.execute(
                    select(career_profiles.c.pending_json).where(career_profiles.c.user_id == owner)
                ).scalar_one()
                if not pending:
                    raise ValueError("No pending import")
                source = json.loads(pending)
                values.update(
                    pending_json=None,
                    sources_json=json.dumps({k: source[k] for k in ("base_source", "bank_source")}),
                )
            result = conn.execute(
                update(career_profiles)
                .where(career_profiles.c.user_id == owner, career_profiles.c.revision == expected)
                .values(**values)
            )
            if result.rowcount != 1:
                raise Conflict("Your career profile changed in another tab. Reload before saving.")

    def preferences(self, owner: int) -> tuple[WritingSettings, set[Provider]]:
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(writing_settings).where(writing_settings.c.user_id == owner))
                .mappings()
                .one_or_none()
            )
        if row is None:
            return WritingSettings(), set()
        keys = {provider for provider, column in KEY_COLUMNS.items() if row[column.name]}
        return WritingSettings.model_validate_json(row["data_json"]), keys

    def _key(self, *, create: bool = False) -> bytes:
        with self.lock:
            if not self.key_path.exists() and create:
                self.key_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                except FileExistsError:
                    pass
                else:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(os.urandom(32))
            try:
                key = self.key_path.read_bytes()
                if len(key) != 32:
                    raise ValueError("Invalid credential key file")
                return key
            except OSError:
                raise ValueError(
                    "Local credential key is missing. "
                    "Restore it or replace the provider key in Settings."
                ) from None

    def set_preferences(
        self, owner: int, settings: WritingSettings, api_key: str = "", *, remove: bool = False
    ) -> None:
        values: dict[str, str | None] = {"data_json": settings.model_dump_json()}
        column = KEY_COLUMNS[settings.provider].name
        if remove:
            values[column] = None
        elif api_key.strip():
            nonce = os.urandom(12)
            ciphertext = AESGCM(self._key(create=True)).encrypt(
                nonce, api_key.strip().encode(), self._key_context(owner, settings.provider)
            )
            values[column] = base64.b64encode(nonce + ciphertext).decode()
        with self.engine.begin() as conn:
            conn.execute(
                insert(writing_settings)
                .values(user_id=owner, **values)
                .on_conflict_do_update(index_elements=["user_id"], set_=values)
            )

    @staticmethod
    def _key_context(owner: int, provider: Provider) -> bytes:
        # Preserve the authenticated data used by existing Gemini credentials.
        return (str(owner) if provider == Provider.GEMINI else f"{owner}:{provider}").encode()

    def api_key(self, owner: int, provider: Provider = Provider.GEMINI) -> str:
        with self.engine.connect() as conn:
            cipher = conn.execute(
                select(KEY_COLUMNS[provider]).where(writing_settings.c.user_id == owner)
            ).scalar_one_or_none()
        if not cipher:
            if provider == Provider.LM_STUDIO:
                return ""
            raise ValueError(f"Add your {provider.label} API key in Settings.")
        data = base64.b64decode(cipher)
        try:
            return (
                AESGCM(self._key())
                .decrypt(data[:12], data[12:], self._key_context(owner, provider))
                .decode()
            )
        except InvalidTag:
            raise ValueError(
                f"Could not decrypt the {provider.label} key. "
                "Restore the local credential key or replace the saved key in Settings."
            ) from None
