"""A shared-volume lease keeps scheduled and manual catalog writers apart."""

import fcntl
from collections.abc import Callable, Coroutine
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import Any, Concatenate

from sqlalchemy import Engine


class CatalogBusy(ValueError):
    pass


@contextmanager
def writer_lock(engine: Engine):
    path = engine.url.database
    if not path or path == ":memory:":
        raise ValueError("Catalog ingestion requires a file-backed SQLite database")
    lock = Path(path).with_suffix(".catalog-writer.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CatalogBusy("Catalog ingestion is busy; retry after the current run") from None
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def writer_busy(engine: Engine) -> bool:
    try:
        with writer_lock(engine):
            return False
    except CatalogBusy:
        return True


def exclusive_catalog[**P, T](
    function: Callable[Concatenate[Engine, P], Coroutine[Any, Any, T]],
) -> Callable[Concatenate[Engine, P], Coroutine[Any, Any, T]]:
    @wraps(function)
    async def wrapped(engine: Engine, *args: P.args, **kwargs: P.kwargs) -> T:
        with writer_lock(engine):
            return await function(engine, *args, **kwargs)

    return wrapped
