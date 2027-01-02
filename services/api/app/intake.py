"""Upload intake: gate each file, claim its hash, store the original once, tell the Invoice Agent.

Order for one file (docs/PROJECT_CONTEXT.md section 9):
  1. upload limits (files and MB per upload)          → rejected 'upload_limit'
  2. content checks in gate.py                         → rejected '<reason>'
  3. this outlet already holds the same bytes          → 'already_uploaded' (row, no blob)
  4. another outlet holds the original                 → 'cross_outlet_copy' (row, no blob, queue message)
       … but that original is still being received    → 'retry' (no row; the browser retries)
  5. claim the hash with a new 'accepted' row          → unique index; if another request won, go to 3
  6. write the blob (never overwritten), mark 'queued', send the queue message
"""
from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote

from . import gate
from .db import Conflict

log = logging.getLogger(__name__)
CLAIM_ATTEMPTS = 3
UPLOAD_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


@dataclass(frozen=True)
class Incoming:
    name: str
    data: bytes


class UploadNotYours(Exception):
    """The upload code belongs to another user or outlet."""


def new_upload_code(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"UPL-{now:%Y%m%d}-" + "".join(secrets.choice(UPLOAD_CODE_ALPHABET) for _ in range(6))


def valid_upload_code(code: str) -> bool:
    return (len(code) == 19 and code.startswith("UPL-") and code[4:12].isdigit() and code[12] == "-"
            and all(c in UPLOAD_CODE_ALPHABET for c in code[13:]))


def _result(name: str, result: str, reason: str | None = None, **extra) -> dict:
    out = {"name": name, "result": result, "reason": reason,
           "message": gate.REASONS.get(reason or "", None)}
    out.update({k: v for k, v in extra.items() if v is not None})
    return out


def process_batch(repo, store, user, outlet_id: str, upload_code: str, files: list[Incoming],
                  settings: dict[str, str], now: datetime | None = None) -> list[dict]:
    limits = gate.Limits.from_settings(settings)
    totals = repo.upload_totals(upload_code)
    if totals["files"] and (totals["first_user"] != user.user_id or totals["last_user"] != user.user_id
                            or totals["outlet_id"] != outlet_id):
        raise UploadNotYours(upload_code)
    max_files = int(float(settings.get("max_upload_files", 500)))
    max_bytes = int(float(settings.get("max_upload_mb_total", 1024))) * 1024 * 1024
    count, total = int(totals["files"]), int(totals["bytes"])
    month = (now or datetime.now(timezone.utc)).strftime("%Y-%m")

    results = []
    for f in files:
        name = gate.clean_name(f.name)
        common = dict(upload_code=upload_code, outlet_id=outlet_id, uploaded_by=user.user_id, original_name=name,
                      size_bytes=len(f.data), sha256=gate.sha256(f.data) if f.data else None)
        if count + 1 > max_files or total + len(f.data) > max_bytes:
            results.append(_reject(repo, common, "upload_limit", name))
        else:
            checked = gate.check(name, f.data, limits)
            if not checked.ok:
                results.append(_reject(repo, common, checked.reason, name, kind=checked.kind))
            else:
                results.append(_accept(repo, store, common, checked, name, month))
        count += 1
        total += len(f.data)
    return results


def _reject(repo, common: dict, reason: str, name: str, kind: str | None = None) -> dict:
    row = repo.insert_file(**common, mime_type=gate.MIME.get(kind or ""), gate_status="rejected", reject_reason=reason,
                           processing_status="not_applicable")
    return _result(name, "rejected", reason, file_code=row["file_code"])


def _accept(repo, store, common: dict, checked: gate.GateResult, name: str, month: str) -> dict:
    outlet_id, sha = common["outlet_id"], common["sha256"]
    for _ in range(CLAIM_ATTEMPTS):
        mine = repo.file_in_outlet(outlet_id, sha)
        if mine:
            row = repo.insert_file(**common, mime_type=checked.mime, gate_status="already_uploaded",
                                   copy_of_file_id=mine["file_id"], page_count=checked.page_count,
                                   processing_status="not_applicable")
            return _result(name, "already_uploaded", file_code=row["file_code"], duplicate_of=mine["file_code"])

        original = repo.original_by_hash(sha)
        if original and original["outlet_id"] != outlet_id:
            if original["processing_status"] == "receiving":
                return _result(name, "retry", message="Another outlet is uploading the same file right now; retrying.")
            try:
                row = repo.insert_file(**common, mime_type=checked.mime, gate_status="cross_outlet_copy",
                                       copy_of_file_id=original["file_id"], page_count=checked.page_count,
                                       processing_status="not_applicable")
            except Conflict:
                continue  # this outlet got the same file a moment ago: re-check
            _notify(store, "uc3.CrossOutletCopy", original.get("blob_path") or "",
                    {**common, **row, "copy_of_file_id": original["file_id"]}, repo)
            return _result(name, "cross_outlet_copy", file_code=row["file_code"], duplicate_of=original["file_code"],
                           original_outlet=original["outlet_id"])

        try:
            row = repo.insert_file(**common, mime_type=checked.mime, gate_status="accepted",
                                   page_count=checked.page_count, converted_from=checked.converted_from,
                                   processing_status="receiving")
        except Conflict:
            continue  # another request claimed this hash first: re-check who holds it

        path = f"{outlet_id}/{month}/{common['upload_code']}/{row['file_code']}{checked.extension}"
        metadata = {"file_code": row["file_code"], "outlet_id": outlet_id, "upload_code": common["upload_code"],
                    "sha256": sha, "uploaded_by": str(common["uploaded_by"]),
                    "original_name": quote(name, safe="")[:1024]}
        try:
            store.put_original(path, checked.content, checked.mime, metadata)
        except Exception as exc:  # the claim is released so the same file can be uploaded again
            log.warning("blob write failed for %s: %s", row["file_code"], type(exc).__name__)
            repo.mark_upload_failed(row["file_id"], f"storage error: {type(exc).__name__}")
            return _result(name, "failed", message="Could not store the file. Please upload it again.",
                           file_code=row["file_code"])
        repo.mark_received(row["file_id"], path, "queued")
        # The API itself tells the Invoice Agent (no Event Grid since 20 Dec 2026).
        _notify(store, "uc3.FileReceived", path, {**common, **row}, repo)
        return _result(name, "accepted", file_code=row["file_code"], pages=checked.page_count,
                       converted_from=checked.converted_from)
    return _result(name, "retry", message="The file was being claimed by another upload; retrying.")


def _notify(store, event_type: str, blob_path: str, file: dict, repo) -> None:
    from .storage import file_message

    try:
        store.send(file_message(event_type, store.blob_url(blob_path), file))
    except Exception as exc:
        # The file is stored and recorded; the follow-up job's housekeeping re-sends it within the hour.
        log.warning("queue message failed for %s: %s", file.get("file_code"), type(exc).__name__)
        repo.audit("system", "ap-api", "intake.queue_failed", "error", "file", file.get("file_code"),
                   new={"event_type": event_type})
