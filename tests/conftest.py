"""Tests never inherit deployment credentials or use the development database."""

import pytest

from remotefit.settings import Settings


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for field in Settings.model_fields.values():
        if isinstance(field.alias, str):
            monkeypatch.delenv(field.alias, raising=False)
    # Web fixtures stay offline; refresh lifecycle tests explicitly enable it.
    monkeypatch.setenv("AUTO_INGEST", "false")
