"""Decoding the Event Grid messages that land on the `new-documents` queue."""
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
    event_type: str = "Microsoft.Storage.BlobCreated"
    file_code: str | None = None   # set when ap-api sent the message (uc3.FileReceived / uc3.CrossOutletCopy)


def decode_message(content: str) -> dict:
    """Event Grid writes JSON; some tools Base64-encode queue messages. Accept both."""
    text = content.strip()
    if not text.startswith("{"):
        try:
            text = base64.b64decode(text, validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError) as exc:
            raise ValueError("queue message is neither JSON nor Base64 JSON") from exc
    return json.loads(text)


def parse_blob_created(content: str) -> NewBlob:
    """Turn one BlobCreated event (or a message ap-api enqueued itself) into a NewBlob."""
    event = decode_message(content)
    if isinstance(event, list):  # Event Grid schema can arrive as a one-item array
        if len(event) != 1:
            raise ValueError("expected exactly one event per message")
        event = event[0]
    event_type = event.get("eventType") or event.get("type")
    if event_type not in ("Microsoft.Storage.BlobCreated", "uc3.FileReceived", "uc3.CrossOutletCopy"):
        raise ValueError(f"unexpected event type {event_type!r}")
    url = event.get("data", {}).get("url", "")
    path = unquote(urlparse(url).path).lstrip("/")
    container, _, blob_path = path.partition("/")
    if not container or not blob_path:
        raise ValueError("event has no blob url")
    file_code = (event.get("uc3") or {}).get("file_code")
    return NewBlob(container=container, blob_path=blob_path, url=url, event_id=str(event.get("id", "")),
                   event_type=event_type, file_code=file_code)
