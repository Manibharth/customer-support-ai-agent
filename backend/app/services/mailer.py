"""Local e-mail delivery.

This app runs offline, so there is no SMTP server. Outgoing e-mails (currently only
password-reset links) are appended to ``data/logs/outbox.log`` (mode 600), the same idea as
Django's console e-mail backend. Swap ``send_mail`` for an SMTP client to send real e-mail.
"""
from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

from app.core.config import get_settings

log = logging.getLogger("app.mailer")


def outbox_path():
    return get_settings().log_path / "outbox.log"


def send_mail(to: str, subject: str, body: str) -> None:
    path = outbox_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"=== {stamp}\nTo: {to}\nSubject: {subject}\n\n{body}\n\n")
    try:
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover
        pass
    log.info("E-mail '%s' written to the local outbox (%s)", subject, path)
