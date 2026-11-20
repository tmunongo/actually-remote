"""Online SQLite backup, authenticated encryption, and non-destructive restore."""

import base64
import binascii
import os
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.engine import make_url

MAGIC = b"ACTUALLYREMOTE-BACKUP-1\n"
MAX_BYTES = 1024 * 1024 * 1024


def key_bytes(value: str) -> bytes:
    try:
        key = base64.b64decode(value, altchars=b"-_", validate=True)
    except ValueError, binascii.Error:
        raise ValueError("BACKUP_KEY must be URL-safe base64 encoding 32 random bytes") from None
    if len(key) != 32:
        raise ValueError("BACKUP_KEY must encode 32 random bytes")
    return key


def snapshot(database_url: str) -> bytes:
    path = make_url(database_url).database
    if not path or path == ":memory:":
        raise ValueError("Backup requires a file-backed SQLite database")
    # backup() includes committed WAL data without copying a live database file.
    with (
        sqlite3.connect(f"file:{quote(str(Path(path).resolve()))}?mode=ro", uri=True) as source,
        sqlite3.connect(":memory:") as memory,
    ):
        pages = source.execute("PRAGMA page_count").fetchone()[0]
        size = source.execute("PRAGMA page_size").fetchone()[0] * pages
        if size > MAX_BYTES:
            raise ValueError(
                "Backup exceeds 1GiB memory safety limit; use streaming backup tooling"
            )
        source.backup(memory, pages=256, sleep=0.01)
        if memory.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Database integrity check failed")
        # SQLite's documented deserialize workaround for a standalone WAL image:
        # https://sqlite.org/c3ref/deserialize.html (header bytes 18 and 19).
        # backup() already incorporates committed WAL pages; normalize only the
        # in-memory image, never the live database or its journal settings.
        content = bytearray(memory.serialize())
        content[18:20] = b"\x01\x01"
        return bytes(content)


def backup(database_url: str, directory: Path, key: str) -> Path:
    cipher = AESGCM(key_bytes(key))
    content = snapshot(database_url)
    nonce = secrets.token_bytes(12)
    encrypted = MAGIC + nonce + cipher.encrypt(nonce, content, MAGIC)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = (
        f"actually-remote-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}.arb"
    )
    target = directory / name
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(encrypted)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target


def restore(archive: Path, target: Path, key: str) -> None:
    cipher = AESGCM(key_bytes(key))
    if target.exists() or target.is_symlink():
        raise ValueError("Restore destination must not exist")
    if archive.stat().st_size > MAX_BYTES + 4096:
        raise ValueError("Archive exceeds safety limit")
    encrypted = archive.read_bytes()
    if not encrypted.startswith(MAGIC):
        raise ValueError("Invalid backup format")
    nonce = encrypted[len(MAGIC) : len(MAGIC) + 12]
    try:
        plain = cipher.decrypt(nonce, encrypted[len(MAGIC) + 12 :], MAGIC)
    except InvalidTag, ValueError:
        raise ValueError("Backup authentication failed: wrong key or damaged archive") from None
    with sqlite3.connect(":memory:") as memory:
        memory.deserialize(plain)
        if memory.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Restored image failed integrity check")
        tables = {
            row[0] for row in memory.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        for name in ("sessions", "login_tokens"):
            if name in tables:
                memory.execute(f"DELETE FROM {name}")
        memory.commit()
        # No existing file is overwritten, even if another restore races us.
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(descriptor)
        try:
            with sqlite3.connect(target) as output:
                memory.backup(output)
        except BaseException:
            target.unlink(missing_ok=True)
            raise


def prune(directory: Path, retention_days: int = 30) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=retention_days)
    count = 0
    for path in directory.glob("actually-remote-*.arb"):
        if (
            not path.is_symlink()
            and path.is_file()
            and datetime.fromtimestamp(path.stat().st_mtime, UTC) < cutoff
        ):
            path.unlink()
            count += 1
    return count
