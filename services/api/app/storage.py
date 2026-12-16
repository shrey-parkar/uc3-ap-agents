"""Blob and queue access for ap-api (storage key in keys mode, managed identity otherwise)."""
from __future__ import annotations

import json
import os
import uuid
from functools import lru_cache
from urllib.parse import quote

from uc3common.settings import get_settings

DOCUMENTS = "documents"


class AzureStore:
    """Writes originals once into `documents` and tells the Invoice Agent through the queue."""

    def __init__(self) -> None:
        from azure.storage.blob import BlobServiceClient
        from azure.storage.queue import QueueClient
        from uc3common.auth import storage_credential

        s = get_settings()
        cred = storage_credential(s.storage_account)
        self.account = s.storage_account
        self.blobs = BlobServiceClient(s.blob_url, credential=cred).get_container_client(DOCUMENTS)
        self.queue = QueueClient(s.queue_url, s.queue_name, credential=cred)
        # With Event Grid on, the BlobCreated event reaches the queue by itself; without it (not
        # registered yet), the API sends the message. Cross-outlet copies always need the API.
        self.api_sends_messages = os.environ.get("API_SENDS_QUEUE_MESSAGE", "true").lower() == "true"

    def blob_url(self, path: str) -> str:
        return f"https://{self.account}.blob.core.windows.net/{DOCUMENTS}/{quote(path)}"

    def put_original(self, path: str, data: bytes, content_type: str, metadata: dict[str, str]) -> None:
        from azure.storage.blob import ContentSettings

        # overwrite=False: an original is written once and never replaced.
        self.blobs.upload_blob(path, data, overwrite=False, metadata=metadata,
                               content_settings=ContentSettings(content_type=content_type))

    def send(self, message: dict) -> None:
        self.queue.send_message(json.dumps(message))


def file_message(event_type: str, blob_url: str, file: dict) -> dict:
    """Same shape as an Event Grid event, so the Invoice Agent reads both the same way."""
    return {
        "id": str(uuid.uuid4()),
        "eventType": event_type,  # uc3.FileReceived | uc3.CrossOutletCopy
        "data": {"url": blob_url},
        "uc3": {k: file.get(k) for k in ("file_id", "file_code", "outlet_id", "upload_code", "sha256", "copy_of_file_id")},
    }


@lru_cache(maxsize=1)
def _store() -> AzureStore:
    return AzureStore()


def get_store() -> AzureStore:
    """FastAPI dependency (tests override it with an in-memory store)."""
    return _store()
