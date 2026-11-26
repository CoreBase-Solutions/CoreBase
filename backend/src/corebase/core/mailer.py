"""Replaceable email delivery port (SMTP for client servers, in-memory/log for dev)."""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from corebase.core.config import Settings, get_settings

logger = logging.getLogger("corebase.mailer")


@dataclass(frozen=True, slots=True)
class OutboundEmail:
    to: str
    subject: str
    body_text: str


class MailerPort(Protocol):
    def send(self, email: OutboundEmail) -> None: ...


class LogMailer:
    """Development mailer that logs outbound messages without opening network sockets."""

    def __init__(self) -> None:
        self.sent: list[OutboundEmail] = []

    def send(self, email: OutboundEmail) -> None:
        self.sent.append(email)
        logger.info("LogMailer captured email to=%s subject=%r", email.to, email.subject)


class SmtpMailer:
    """Standard SMTP/STARTTLS mailer for client-hosted deployments."""

    def __init__(self, settings: Settings) -> None:
        self._cfg = settings

    def send(self, email: OutboundEmail) -> None:
        if not self._cfg.smtp_host:
            raise RuntimeError("COREBASE_SMTP_HOST is not configured.")
        msg = EmailMessage()
        msg["From"] = self._cfg.smtp_from_email
        msg["To"] = email.to
        msg["Subject"] = email.subject
        msg.set_content(email.body_text)

        with smtplib.SMTP(self._cfg.smtp_host, self._cfg.smtp_port, timeout=15) as client:
            if self._cfg.smtp_use_tls:
                client.starttls()
            if self._cfg.smtp_username and self._cfg.smtp_password:
                client.login(
                    self._cfg.smtp_username,
                    self._cfg.smtp_password.get_secret_value(),
                )
            client.send_message(msg)


def get_mailer(settings: Settings | None = None) -> MailerPort:
    cfg = settings or get_settings()
    if cfg.smtp_host:
        return SmtpMailer(cfg)
    return LogMailer()
