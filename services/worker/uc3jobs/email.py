"""Azure Communication Services Email over REST with an Entra token.

Every send is checked against the allow-list first; a refused address is never sent to.
"""
from __future__ import annotations

import requests

from uc3common.identity import SCOPE_COMMUNICATION, bearer

ACS_EMAIL_API_VERSION = "2023-03-31"


class NotAllowed(Exception):
    pass


def check_allowed(to: list[str], allow_list: list[str]) -> None:
    allowed = {a.lower() for a in allow_list}
    refused = [a for a in to if a.lower() not in allowed]
    if not to:
        raise NotAllowed("no recipients")
    if refused:
        raise NotAllowed(f"{len(refused)} recipient(s) not on the allow-list")


def send(endpoint: str, sender: str, to: list[str], subject: str, text: str,
         allow_list: list[str], client_id: str | None = None) -> str:
    """Send a plain-text email; returns the ACS operation id (stored in audit.audit_events, action email.sent)."""
    check_allowed(to, allow_list)
    resp = requests.post(
        f"{endpoint.rstrip('/')}/emails:send",
        params={"api-version": ACS_EMAIL_API_VERSION},
        headers={"Authorization": f"Bearer {bearer(SCOPE_COMMUNICATION, client_id)}"},
        json={
            "senderAddress": sender,
            "content": {"subject": subject, "plainText": text},
            "recipients": {"to": [{"address": a} for a in to]},
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.headers.get("operation-id") or resp.json().get("id", "")
