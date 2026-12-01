"""Environment-only operational settings; personal preferences belong in profiles."""

import ipaddress
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import EmailStr, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="",
        extra="ignore",
        env_file=".env",
        env_file_encoding="utf-8",
        hide_input_in_errors=True,
    )

    environment: Literal["dev", "prod"] = Field(default="dev", alias="REMOTEFIT_ENV")
    secret_key: SecretStr = Field(default=SecretStr("dev-only-change-me"), alias="SECRET_KEY")
    database_url: str = Field(default="sqlite:///data/actually-remote.db", alias="DATABASE_URL")
    base_url: str = Field(default="http://localhost:8000", alias="BASE_URL")
    lm_studio_base_url: str = Field(default="http://127.0.0.1:1234/v1", alias="LM_STUDIO_BASE_URL")
    trusted_proxy_ips: list[str] = Field(default_factory=list, alias="TRUSTED_PROXY_IPS")
    dev_autologin: str | None = Field(default=None, alias="REMOTEFIT_DEV_AUTOLOGIN")
    mailer_backend: Literal["console", "smtp"] = Field(default="console", alias="MAILER_BACKEND")
    smtp_host: str | None = Field(default=None, alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT", ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl"] = Field(default="starttls", alias="SMTP_SECURITY")
    smtp_username: str | None = Field(default=None, alias="SMTP_USERNAME")
    smtp_password: SecretStr | None = Field(default=None, alias="SMTP_PASSWORD")
    mail_from: str | None = Field(default=None, alias="MAIL_FROM")

    public_job_indexing: bool = Field(default=True, alias="PUBLIC_JOB_INDEXING")
    contact_email: EmailStr | None = Field(default=None, alias="CONTACT_EMAIL")
    backup_key: SecretStr | None = Field(default=None, alias="BACKUP_KEY")
    backup_directory: Path = Field(default=Path("data/backups"), alias="BACKUP_DIRECTORY")
    ingest_interval_hours: int = Field(default=8, ge=6, le=12, alias="INGEST_INTERVAL_HOURS")
    auto_ingest: bool = Field(default=True, alias="AUTO_INGEST")

    @field_validator("lm_studio_base_url")
    @classmethod
    def lm_studio_address(cls, value: str) -> str:
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or url.query
            or url.fragment
            or url.port == 0
        ):
            raise ValueError(
                "LM_STUDIO_BASE_URL requires an HTTP(S) API base URL without credentials"
            )
        return value.rstrip("/")

    @field_validator("trusted_proxy_ips")
    @classmethod
    def exact_proxy_addresses(cls, values: list[str]) -> list[str]:
        try:
            return list(dict.fromkeys(str(ipaddress.ip_address(value)) for value in values))
        except ValueError:
            raise ValueError(
                "TRUSTED_PROXY_IPS accepts exact IP addresses, never wildcards or networks"
            ) from None

    @model_validator(mode="after")
    def validate_deployment(self) -> Self:
        if not self.database_url.startswith("sqlite:///"):
            raise ValueError("This release supports SQLite only")
        if self.mailer_backend == "smtp" and (not self.smtp_host or not self.mail_from):
            raise ValueError("SMTP requires SMTP_HOST and MAIL_FROM")
        if self.environment == "prod":
            if (self.smtp_host or "").casefold() == "sandbox.smtp.mailtrap.io":
                raise ValueError("Production requires Mailtrap live sending, not the sandbox inbox")
            if not self.contact_email:
                raise ValueError("Production requires a public CONTACT_EMAIL for privacy/takedowns")
            secret = self.secret_key.get_secret_value()
            if len(secret) < 32 or secret.lower().startswith(
                ("dev", "change", "default", "replace")
            ):
                raise ValueError(
                    "Production requires a non-default SECRET_KEY of at least 32 chars"
                )
            if self.dev_autologin is not None or self.mailer_backend == "console":
                raise ValueError("Production forbids dev autologin and the console mailer")
            parsed = urlsplit(self.base_url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
            ):
                raise ValueError("Production BASE_URL must be an HTTPS origin")
            if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
                raise ValueError("BASE_URL must be an origin without a path, query or fragment")
            if not self.smtp_host or not self.mail_from:
                raise ValueError("Production SMTP requires SMTP_HOST and MAIL_FROM")
        return self
