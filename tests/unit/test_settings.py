import pytest
from pydantic import ValidationError

from remotefit.settings import Settings


def production(monkeypatch):
    values = {
        "REMOTEFIT_ENV": "prod",
        "SECRET_KEY": "83cfcba4e89f82f437f3adb0a29381e1e503f162",
        "BASE_URL": "https://jobs.example.org",
        "MAILER_BACKEND": "smtp",
        "SMTP_HOST": "smtp.example.org",
        "MAIL_FROM": "signin@example.org",
        "CONTACT_EMAIL": "contact@example.org",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)


def test_dev_defaults_and_environment_override(monkeypatch):
    assert Settings().environment == "dev"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///data/custom.db")
    assert Settings().database_url == "sqlite:///data/custom.db"


def test_production_configuration(monkeypatch):
    production(monkeypatch)
    assert Settings().environment == "prod"
    assert "83cfcba4" not in repr(Settings())


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("SECRET_KEY", ""),
        ("SECRET_KEY", "dev-only-change-me"),
        ("SECRET_KEY", "default" * 10),
        ("MAILER_BACKEND", "console"),
        ("REMOTEFIT_DEV_AUTOLOGIN", "test@example.org"),
        ("REMOTEFIT_DEV_AUTOLOGIN", ""),
        ("BASE_URL", "http://example.org"),
        ("BASE_URL", "https://"),
        ("BASE_URL", "https://user:password@example.org"),
        ("BASE_URL", "https://example.org/path"),
        ("SMTP_HOST", ""),
        ("MAIL_FROM", ""),
    ],
)
def test_unsafe_production_refuses_start(monkeypatch, key, value):
    production(monkeypatch)
    monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError):
        Settings()


def test_prod_without_a_secret_refuses_start(monkeypatch):
    production(monkeypatch)
    monkeypatch.delenv("SECRET_KEY")
    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize("value", [["*"], ["0.0.0.0/0"], ["172.18.0.0/16"], ["proxy.example.org"]])
def test_proxy_trust_cannot_be_wildcard_network_or_hostname(value):
    with pytest.raises(ValidationError):
        Settings(TRUSTED_PROXY_IPS=value)


def test_production_contact_is_required(monkeypatch):
    production(monkeypatch)
    monkeypatch.delenv("CONTACT_EMAIL")
    with pytest.raises(ValidationError):
        Settings()


def test_mailtrap_sandbox_cannot_be_a_production_signin_provider(monkeypatch):
    production(monkeypatch)
    monkeypatch.setenv("SMTP_HOST", "sandbox.smtp.mailtrap.io")
    with pytest.raises(ValidationError):
        Settings()
