"""Bounded SMTP delivery for worker use only."""

import smtplib
import ssl
from email.message import EmailMessage

from omni_filmmaker.infrastructure.settings import Settings


class SMTPMail:
    """Send messages using explicit settings and TLS outside local capture services.

    Args:
        settings: Validated SMTP configuration.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def send(self, destination: str, subject: str, body: str) -> None:
        """Send body with subject to destination; propagate transport failure for retry."""
        settings = self.settings
        if not settings.smtp_starttls and settings.smtp_host not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            raise ValueError("External SMTP requires TLS")
        message = EmailMessage()
        message["From"] = settings.smtp_from
        message["To"] = destination
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
            if settings.smtp_starttls:
                server.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                server.login(
                    settings.smtp_user, settings.smtp_password.get_secret_value()
                )
            server.send_message(message)
