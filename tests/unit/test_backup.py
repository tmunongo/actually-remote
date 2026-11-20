import base64
import os
import sqlite3

import pytest

from remotefit.ops.backup import MAGIC, backup, restore


def test_encrypted_online_wal_snapshot_and_restore(tmp_path):
    database = tmp_path / "source.db"
    key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    with sqlite3.connect(database) as live:
        live.execute("PRAGMA journal_mode=WAL")
        live.execute("CREATE TABLE private_data(email TEXT)")
        live.execute("INSERT INTO private_data VALUES ('synthetic@example.org')")
        live.commit()
        archive = backup(f"sqlite:///{database}", tmp_path / "backups", key)
        assert archive.read_bytes().startswith(MAGIC)
        assert b"synthetic@example.org" not in archive.read_bytes()
        assert archive.stat().st_mode & 0o777 == 0o600
        target = tmp_path / "restored.db"
        restore(archive, target, key)
        with sqlite3.connect(target) as restored:
            assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert (
                restored.execute("SELECT email FROM private_data").fetchone()[0]
                == "synthetic@example.org"
            )
        with pytest.raises(ValueError, match="must not exist"):
            restore(archive, target, key)
        assert live.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_wrong_key_tampering_and_missing_key_fail_closed(tmp_path):
    database = tmp_path / "source.db"
    with sqlite3.connect(database) as conn:
        conn.execute("CREATE TABLE test(value INTEGER)")
    key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    archive = backup(f"sqlite:///{database}", tmp_path, key)
    target = tmp_path / "no.db"
    with pytest.raises(ValueError, match="authentication"):
        restore(archive, target, base64.urlsafe_b64encode(os.urandom(32)).decode())
    assert not target.exists()
    data = archive.read_bytes()
    archive.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    with pytest.raises(ValueError, match="authentication"):
        restore(archive, target, key)
    assert not target.exists()
    with pytest.raises(ValueError, match="BACKUP_KEY"):
        backup(f"sqlite:///{database}", tmp_path, "placeholder")


def test_restore_revokes_credentials_and_retention_prunes_only_old_archives(tmp_path):
    from datetime import UTC, datetime, timedelta

    from remotefit.ops.backup import prune

    source = tmp_path / "credentials.db"
    with sqlite3.connect(source) as conn:
        conn.execute("CREATE TABLE sessions(id_hash TEXT)")
        conn.execute("CREATE TABLE login_tokens(token_hash TEXT)")
        conn.execute("INSERT INTO sessions VALUES ('hashed-session')")
        conn.execute("INSERT INTO login_tokens VALUES ('hashed-token')")
    key = base64.urlsafe_b64encode(os.urandom(32)).decode()
    archive = backup(f"sqlite:///{source}", tmp_path, key)
    destination = tmp_path / "revoked.db"
    restore(archive, destination, key)
    with sqlite3.connect(destination) as conn:
        assert conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM login_tokens").fetchone()[0] == 0
    old = (datetime.now(UTC) - timedelta(days=31)).timestamp()
    os.utime(archive, (old, old))
    untouched = tmp_path / "unrelated.db"
    untouched.write_bytes(b"unrelated")
    assert prune(tmp_path) == 1
    assert untouched.exists() and not archive.exists()


def test_single_writer_lease_prevents_overlapping_catalog_work(tmp_path):
    from remotefit.ops.writer import writer_lock
    from remotefit.store.database import build_engine

    engine = build_engine(f"sqlite:///{tmp_path}/writers.db")
    with writer_lock(engine):
        with pytest.raises(ValueError, match="busy"):
            with writer_lock(engine):
                pytest.fail("Second writer acquired the lease")
    with writer_lock(engine):
        pass
    engine.dispose()
