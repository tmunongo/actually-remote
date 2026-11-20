import logging

from pydantic import ValidationError

from remotefit.auth.mailer import Mailer
from remotefit.auth.rate_limit import RateLimiter
from remotefit.auth.repository import AuthStore, normalize_email

GENERIC_RESPONSE = "If that address can receive mail, we've sent a link."


class LoginService:
    def __init__(self, store: AuthStore, mailer: Mailer, limiter: RateLimiter, base_url: str):
        self.store, self.mailer, self.limiter, self.base_url = store, mailer, limiter, base_url

    def request_link(self, email: str, ip: str) -> None:
        ip_allowed = self.limiter.allow("login-ip", ip, 10, 3600)
        try:
            email = normalize_email(email)
        except ValidationError, ValueError:
            return
        email_allowed = self.limiter.allow("login-email", email, 3, 3600)
        if not ip_allowed or not email_allowed:
            return
        token = self.store.issue(email)
        try:
            self.mailer.send_login_link(
                email, f"{self.base_url.rstrip('/')}/signin/confirm?token={token}"
            )
        except Exception as exc:
            logging.getLogger("remotefit.mail").warning(
                "mail_delivery_failed", extra={"error_type": type(exc).__name__}
            )
            # Enumeration-safe UI, no SMTP exception text containing recipients,
            # credentials or token links enters the request or error logs.
            return
