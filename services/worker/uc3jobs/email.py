"""Azure Communication Services Email over REST (Entra token or signed with the access key).

Every send is checked against the allow-list first; a refused address is never sent to.
"""
from __future__ import annotations

import json

import requests

from uc3common.auth import acs_headers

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
    url = f"{endpoint.rstrip('/')}/emails:send?api-version={ACS_EMAIL_API_VERSION}"
    body = json.dumps({
        "senderAddress": sender,
        "content": {"subject": subject, "plainText": text},
        "recipients": {"to": [{"address": a} for a in to]},
    }).encode("utf-8")
    # The exact bytes are signed in keys mode, so they are sent as-is (data=, not json=).
    resp = requests.post(url, data=body, timeout=30,
                         headers={"Content-Type": "application/json", **acs_headers("POST", url, body, client_id)})
    resp.raise_for_status()
    return resp.headers.get("operation-id") or resp.json().get("id", "")
