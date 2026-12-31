"""Outbound e-mail (A-1 / D-33): synchronous SMTP after commit, bounded by a timeout, until the Phase 4
outbox takes over. Locally the SMTP host is Mailpit (no real delivery). Message bodies may carry one-time
links; they are never logged (P2-11): only the template name and outcome are.
"""

import asyncio
import smtplib
from email.message import EmailMessage
from typing import Protocol

import structlog

log = structlog.get_logger()


class Mailer(Protocol):
    async def send(self, to: str, subject: str, body: str, *, template: str) -> bool: ...


class SmtpMailer:
    def __init__(self, host: str, port: int, sender: str, timeout_s: float) -> None:
        self._host, self._port, self._sender, self._timeout = host, port, sender, timeout_s

    def _send_sync(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as smtp:
            smtp.send_message(message)

    async def send(self, to: str, subject: str, body: str, *, template: str) -> bool:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, subject
        message.set_content(body)
        try:
            await asyncio.wait_for(asyncio.to_thread(self._send_sync, message), timeout=self._timeout + 1)
        except (OSError, smtplib.SMTPException, TimeoutError):
            log.warning("mail.failed", template=template)
            return False
        log.info("mail.sent", template=template)
        return True
