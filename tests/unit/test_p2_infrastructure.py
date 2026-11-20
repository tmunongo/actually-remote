import json
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from fastapi import Request
from pydantic import SecretStr

from remotefit.auth.mailer import SMTPMailer
from remotefit.auth.rate_limit import MemoryRateLimiter
from remotefit.auth.security import client_ip
from remotefit.services.profiles import ProfileInput, audience
from remotefit.settings import Settings


def test_dotenv_and_environment_precedence(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "MAILER_BACKEND=smtp\nSMTP_HOST=sandbox.smtp.mailtrap.io\nSMTP_PORT=2525\n"
        "SMTP_USERNAME=test-user\nSMTP_PASSWORD=test-password\nMAIL_FROM=signin@example.org\n"
    )
    monkeypatch.setitem(Settings.model_config, "env_file", env_file)
    s = Settings()
    assert s.smtp_host == "sandbox.smtp.mailtrap.io" and s.smtp_port == 2525
    assert s.smtp_password is not None
    assert s.smtp_password.get_secret_value() == "test-password"
    assert "test-password" not in repr(s)
    monkeypatch.setenv("SMTP_PORT", "587")
    assert Settings().smtp_port == 587


def test_smtp_requires_tls_before_credentials():
    settings = Settings(
        MAILER_BACKEND="smtp",
        SMTP_HOST="smtp.example.org",
        SMTP_PORT=2525,
        SMTP_USERNAME="account",
        SMTP_PASSWORD=SecretStr("secret"),
        MAIL_FROM="signin@example.org",
    )
    smtp = MagicMock()
    with patch("smtplib.SMTP") as constructor:
        constructor.return_value.__enter__.return_value = smtp
        SMTPMailer(settings).send_login_link(
            "alice@example.org", "https://example.org/signin/confirm?token=private"
        )
    names = [call[0] for call in smtp.method_calls]
    assert names.index("starttls") < names.index("login") < names.index("send_message")
    message = smtp.send_message.call_args.args[0]
    assert message["To"] == "alice@example.org" and "private" in message.get_content()


def test_rate_limiter_hashes_keys_and_refills():
    clock = [0.0]
    limiter = MemoryRateLimiter("secret", lambda: clock[0])
    assert limiter.allow("email", "alice@example.org", 2, 60)
    assert limiter.allow("email", "alice@example.org", 2, 60)
    assert not limiter.allow("email", "alice@example.org", 2, 60)
    assert "alice" not in json.dumps(limiter.buckets)
    clock[0] = 30
    assert limiter.allow("email", "alice@example.org", 2, 60)


def test_forwarded_ip_only_from_trusted_proxies():
    app = MagicMock()
    app.state.settings.trusted_proxy_ips = []

    def request(peer, forwarded):
        return Request(
            {
                "type": "http",
                "app": app,
                "client": (peer, 80),
                "headers": [(b"x-forwarded-for", forwarded.encode())],
            }
        )

    assert client_ip(request("10.0.0.2", "203.0.113.7")) == "10.0.0.2"
    app.state.settings.trusted_proxy_ips = ["10.0.0.2", "10.0.0.3"]
    assert client_ip(request("10.0.0.2", "1.2.3.4, 203.0.113.7, 10.0.0.3")) == "203.0.113.7"
    assert client_ip(request("10.0.0.2", "malformed")) == "10.0.0.2"


def test_timezone_defaults_and_dst_are_per_viewer():
    zw = audience({"resident_country": "ZW"})
    assert zw is not None and zw.utc_offset == 2
    winter = audience({"resident_country": "GB"}, datetime(2026, 1, 1, tzinfo=UTC))
    summer = audience({"resident_country": "GB"}, datetime(2026, 7, 1, tzinfo=UTC))
    assert winter is not None and winter.utc_offset == 0
    assert summer is not None and summer.utc_offset == 1
    assert audience({}) is None
    assert ProfileInput(resident_country="ZW", timezone="Africa/Harare").share_outcomes is False
