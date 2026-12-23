"""Outbound mail for account recovery.

SMTP is an optional real integration.  Tests may inject any object with the
same ``send(to, subject, text)`` method.  No message content is logged.
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage


class SMTPMailer:
    def __init__(self, config, *, smtp_factory=None):
        self.config = config
        self._factory = smtp_factory or smtplib.SMTP

    def send(self, to, subject, text):
        message = EmailMessage()
        message["From"] = self.config["from"]
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)
        client = self._factory(self.config["host"], self.config["port"],
                               timeout=self.config.get("timeoutSec", 15))
        try:
            client.ehlo()
            if self.config.get("starttls", True):
                client.starttls()
                client.ehlo()
            if self.config.get("username"):
                client.login(self.config["username"], self.config["password"])
            client.send_message(message)
        finally:
            try:
                client.quit()
            except Exception:
                client.close()


class NullMailer:
    """Used when delivery is intentionally disabled; callers must handle it."""

    def send(self, to, subject, text):
        return None


class MemoryMailer:
    """Deterministic test double, never selected by application configuration."""

    def __init__(self):
        self.messages = []

    def send(self, to, subject, text):
        self.messages.append({"to": to, "subject": subject, "text": text})


def mailer_from_config(auth, *, smtp_factory=None):
    smtp = auth.get("smtp") if auth else None
    if not smtp:
        return NullMailer()
    return SMTPMailer(smtp, smtp_factory=smtp_factory)
