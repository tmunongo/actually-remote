"""Rehearse encrypted backup + restore on a synthetic full-schema database."""

import base64
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from sqlalchemy import func, select

from remotefit.auth.repository import AuthStore
from remotefit.career.models import CareerProfile, WritingSettings
from remotefit.career.store import CareerStore
from remotefit.documents.store import DocumentStore
from remotefit.domain.search import SearchParams
from remotefit.ops.backup import backup, restore
from remotefit.services.assessment import reassess
from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.migrate import migrate
from remotefit.store.models import companies, jobs
from remotefit.store.search import SQLiteSearchIndex


def main():
    Settings.model_config["env_file"] = None
    for field in Settings.model_fields.values():
        if isinstance(field.alias, str):
            os.environ.pop(field.alias, None)
    with tempfile.TemporaryDirectory(prefix="remotefit-restore-drill-") as directory:
        root = Path(directory)
        url = f"sqlite:///{root}/source.db"
        os.environ["DATABASE_URL"] = url
        migrate()
        engine = build_engine(url)
        with engine.begin() as conn:
            conn.execute(
                companies.insert().values(
                    id=1, name="Restore fixture", slug="restore-fixture", first_seen_at="now"
                )
            )
            conn.execute(
                jobs.insert(),
                [
                    dict(
                        id=n,
                        company_id=1,
                        source="lever",
                        external_id=str(n),
                        url="https://example.invalid/job",
                        title=f"Python engineer {n}",
                        location_raw="Worldwide",
                        description_text="Work from anywhere in the world",
                        workplace_type="remote",
                        content_hash=str(n),
                        first_seen_at="now",
                        last_seen_at="now",
                    )
                    for n in range(1, 101)
                ],
            )
        reassess(engine)
        raw, auth = AuthStore(engine).dev_login("restore-drill@example.org")
        AuthStore(engine).issue("another-synthetic@example.org")
        career = CareerStore(engine)
        career.save(
            auth.user.id, CareerProfile(name="Restore Example", summary="Synthetic career fact."), 0
        )
        career.set_preferences(auth.user.id, WritingSettings(), "synthetic-restore-key")
        draft_id = DocumentStore(engine).create(
            auth.user.id,
            {
                "company": "Restore fixture",
                "title": "Engineer",
                "description": "Synthetic job description.",
            },
            career.get(auth.user.id)[0],
            "A4",
        )
        DocumentStore(engine).save(
            auth.user.id,
            draft_id,
            1,
            "# Restore Example\n\nMy saved revision.",
            "Synthetic letter.",
            "A4",
        )
        # Leave the source engine alive: the backup must include committed WAL data.
        key = base64.urlsafe_b64encode(os.urandom(32)).decode()
        archive = backup(url, root / "encrypted", key)
        destination = root / "restored.db"
        restore(archive, destination, key)
        restored = build_engine(f"sqlite:///{destination}")
        with sqlite3.connect(destination) as conn:
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM login_tokens").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM users").fetchone()[0] == 1
            assert conn.execute("SELECT count(*) FROM profiles").fetchone()[0] == 1
        assert (
            SQLiteSearchIndex(restored).search(SearchParams(q="python"), user_id=None)["total"]
            == 100
        )
        assert CareerStore(restored).get(auth.user.id)[0].summary == "Synthetic career fact."
        assert CareerStore(restored).api_key(auth.user.id) == "synthetic-restore-key"
        assert (
            DocumentStore(restored).revision(auth.user.id, draft_id)["cover_md"]
            == "Synthetic letter."
        )
        assert AuthStore(restored).resolve(raw) is None
        assert AuthStore(engine).resolve(raw) is not None
        with engine.connect() as conn:
            assert conn.execute(select(func.count()).select_from(jobs)).scalar_one() == 100
        report = {
            "status": "passed",
            "synthetic_jobs": 100,
            "online_wal_backup": True,
            "encrypted_at_rest": True,
            "full_schema_integrity": True,
            "fts_restored": True,
            "career_and_document_revisions_restored": True,
            "credential_decrypts_with_separate_local_key": True,
            "accounts_and_profiles_restored": True,
            "sessions_and_login_tokens_revoked": True,
            "source_unchanged": True,
            "archive_bytes": archive.stat().st_size,
            "method": (
                "Synthetic data only; ephemeral random backup key; "
                "no real .env, account data, SMTP or production destination."
            ),
        }
        Path("docs/restore-report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
        restored.dispose()
        engine.dispose()


if __name__ == "__main__":
    main()
