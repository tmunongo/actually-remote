"""Serialize schema changes across containers, then replace this process."""

import fcntl
import os
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

from remotefit.settings import Settings
from remotefit.store.migrate import migrate


def main():
    settings = Settings()
    path = make_url(settings.database_url).database
    if not path or path == ":memory:":
        raise ValueError("Container deployment requires persistent SQLite")
    lock = Path(path).with_suffix(".schema.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        migrate()
    if len(sys.argv) < 2:
        raise ValueError("Container command required")
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
