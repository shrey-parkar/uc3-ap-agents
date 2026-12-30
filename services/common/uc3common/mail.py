"""Email through SMTP (a dedicated team Gmail account, decided 20 Dec 2026).

- STARTTLS on port 587; signs in with SMTP_USER and the app password SMTP_PASSWORD (a secret).
- Every send is checked against the allow-list first; a refused address is never sent to.
- Emails are HTML with a plain-text copy: tables and a link; no attachments, no bank details.
- Shared by the API (sign-in codes, notices) and the agents.
"""
from __future__ import annotations

import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from uc3common.auth import smtp_password


class NotAllowed(Exception):
    pass


def check_allowed(to: list[str], allow_list: list[str]) -> None:
    allowed = {a.lower() for a in allow_list}
    refused = [a for a in to if a.lower() not in allowed]
    if not to:
        raise NotAllowed("no recipients")
    if refused:
        raise NotAllowed(f"{len(refused)} recipient(s) not on the allow-list")


def build_message(sender: str, to: list[str], subject: str, text: str, html: str | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False, usegmt=True)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1] if "@" in sender else "uc3.local")
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def send(settings, to: list[str], subject: str, text: str, smtp_factory=smtplib.SMTP, html: str | None = None) -> str:
    """Send an email (plain text, plus HTML when given) to allow-listed addresses. Returns the Message-ID."""
    check_allowed(to, settings.email_allow_list)
    if not settings.smtp_user or not settings.email_sender:
        raise RuntimeError("SMTP_USER and EMAIL_SENDER must be set (infra/config.env or .env.local)")
    msg = build_message(settings.email_sender, to, subject, text, html)
    context = ssl.create_default_context()
    with smtp_factory(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
        smtp.ehlo()
        smtp.starttls(context=context)
        smtp.ehlo()
        smtp.login(settings.smtp_user, smtp_password())
        smtp.send_message(msg)
    return str(msg["Message-ID"] or uuid.uuid4())
