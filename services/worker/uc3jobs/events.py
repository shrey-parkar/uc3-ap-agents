"""Decoding the messages ap-api puts on the `new-documents` queue (no Event Grid since 20 Dec 2026).

ap-api sends one message per accepted file (uc3.FileReceived) and per cross-outlet copy
(uc3.CrossOutletCopy). Files dropped straight into Blob storage are never processed: they did not
pass the intake gate."""
from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from urllib.parse import unquote, urlparse


@dataclass(frozen=True)
class NewBlob:
    container: str
    blob_path: str
    url: str
    event_id: str
    event_type: str = "uc3.FileReceived"
    file_code: str | None = None
    file_id: int | None = None
    outlet_id: str | None = None
    sha256: str | None = None
    copy_of_file_id: int | None = None


def decode_message(content: str) -> dict:
    """ap-api writes JSON; some tools Base64-encode queue messages. Accept both."""
    text = content.strip()
    if not text.startswith("{"):
        try:
            text = base64.b64decode(text, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError) as exc:
            raise ValueError("queue message is neither JSON nor Base64 JSON") from exc
    return json.loads(text)


def parse_blob_created(content: str) -> NewBlob:
    """Turn one message from ap-api into a NewBlob."""
    event = decode_message(content)
    if isinstance(event, list):
        if len(event) != 1:
            raise ValueError("expected exactly one event per message")
        event = event[0]
    event_type = event.get("eventType") or event.get("type")
    if event_type not in ("uc3.FileReceived", "uc3.CrossOutletCopy"):
        raise ValueError(f"unexpected event type {event_type!r}")
    url = event.get("data", {}).get("url", "")
    path = unquote(urlparse(url).path).lstrip("/")
    container, _, blob_path = path.partition("/")
    if not container or not blob_path:
        raise ValueError("event has no blob url")
    u = event.get("uc3") or {}
    return NewBlob(container=container, blob_path=blob_path, url=url, event_id=str(event.get("id", "")),
                   event_type=event_type, file_code=u.get("file_code"),
                   file_id=int(u["file_id"]) if u.get("file_id") is not None else None,
                   outlet_id=u.get("outlet_id"), sha256=u.get("sha256"),
                   copy_of_file_id=int(u["copy_of_file_id"]) if u.get("copy_of_file_id") is not None else None)
