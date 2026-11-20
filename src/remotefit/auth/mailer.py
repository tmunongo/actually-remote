"""Console is explicitly development-only; SMTP never falls back to plaintext."""

import smtplib
import ssl
import sys
from email.message import EmailMessage
from typing import Protocol

from remotefit.settings import Settings


class Mailer(Protocol):
    def send_login_link(self, email: str, link: str) -> None: ...


class ConsoleMailer:
    def send_login_link(self, email: str, link: str) -> None:
        # Deliberate dev shortcut specified by the plan, separate from logs.
        print(f"Development sign-in link: {link}", file=sys.stderr)


class SMTPMailer:
    def __init__(self, settings: Settings):
        self.settings = settings

    def send_login_link(self, email: str, link: str) -> None:
        s = self.settings
        if not s.smtp_host or not s.mail_from:
            raise ValueError("SMTP_HOST and MAIL_FROM are required for SMTP")
        message = EmailMessage()
        message["From"] = s.mail_from
        message["To"] = email
        message["Subject"] = "Your Actually Remote sign-in link"
        message.set_content(
            f"Sign in to Actually Remote:\n\n{link}\n\n"
            "This link expires in 15 minutes and can be used once.\n"
            "Open it, then select the sign-in button to continue.\n"
            "If you did not request this, you can ignore this message."
        )
        context = ssl.create_default_context()
        connection = (
            smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=15, context=context)
            if s.smtp_security == "ssl"
            else smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15)
        )
        with connection as smtp:
            smtp.ehlo()
            if s.smtp_security == "starttls":
                smtp.starttls(context=context)
                smtp.ehlo()
            if s.smtp_username:
                smtp.login(
                    s.smtp_username, s.smtp_password.get_secret_value() if s.smtp_password else ""
                )
            smtp.send_message(message)


def configured_mailer(settings: Settings) -> Mailer:
    return SMTPMailer(settings) if settings.mailer_backend == "smtp" else ConsoleMailer()
