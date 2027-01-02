"""Blob and queue access for ap-api (storage key in keys mode, managed identity otherwise).

The API puts the intake queue message itself after saving each original (no Event Grid), reads stored
files to stream them to signed-in users (no public blob links), and asks for payment runs (Run now)."""
from __future__ import annotations

import json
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
        self.payment_queue = QueueClient(s.queue_url, s.payment_queue_name, credential=cred)
        self.svc = BlobServiceClient(s.blob_url, credential=cred)

    def blob_url(self, path: str) -> str:
        return f"https://{self.account}.blob.core.windows.net/{DOCUMENTS}/{quote(path)}"

    def put_original(self, path: str, data: bytes, content_type: str, metadata: dict[str, str]) -> None:
        from azure.storage.blob import ContentSettings

        # overwrite=False: an original is written once and never replaced.
        self.blobs.upload_blob(path, data, overwrite=False, metadata=metadata,
                               content_settings=ContentSettings(content_type=content_type))

    def send(self, message: dict) -> None:
        self.queue.send_message(json.dumps(message))

    def send_payment_run(self, message: dict) -> None:
        self.payment_queue.send_message(json.dumps(message))

    def list_outputs(self) -> list[dict]:
        """Excel exports in the outputs container: [{name, size, last_modified}]."""
        return _list_outputs(self.svc)

    def read(self, container: str, path: str) -> bytes | None:
        """A stored file (documents/… or outputs/…), or None if it does not exist."""
        from azure.core.exceptions import ResourceNotFoundError

        try:
            return self.svc.get_container_client(container).download_blob(path).readall()
        except ResourceNotFoundError:
            return None


def _list_outputs(svc) -> list[dict]:
    out = []
    cc = svc.get_container_client("outputs")
    for b in cc.list_blobs():
        if b.name.endswith(".xlsx") and ("AP_IMPORT_" in b.name or "PETTY_CASH_" in b.name):
            out.append({"name": b.name, "size": b.size,
                        "last_modified": b.last_modified.isoformat() if b.last_modified else None})
    return out


def file_message(event_type: str, blob_url: str, file: dict) -> dict:
    """One intake queue message (uc3jobs.events.parse_blob_created reads it)."""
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
