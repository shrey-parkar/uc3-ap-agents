"""In-memory stand-ins for the database and storage, used by the API tests.

FakeRepo enforces the same unique rules as db/migrations/V004 (one accepted original per hash,
one file per outlet per hash), so race and duplicate handling is tested for real.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

SEED_USERS = [
    ("staff.outlet01@uc3-demo.test", "Outlet 1 Staff", "staff", "outlet-01"),
    ("staff.outlet02@uc3-demo.test", "Outlet 2 Staff", "staff", "outlet-02"),
    ("accountant.a@uc3-demo.test", "Accountant A", "accountant", None),
    ("owner@uc3-demo.test", "Owner", "owner", None),
    ("admin@uc3-demo.test", "Admin", "admin", None),
]
OUTLETS = [{"outlet_id": f"outlet-0{i}", "outlet_code": c, "name_en": f"Outlet {i}", "name_ar": "", "emirate": "Dubai",
            "area": "x"} for i, c in enumerate(["MAR", "DTN", "MLL", "AUH", "JBR", "SHJ"], 1)]


class FakeRepo:
    def __init__(self, settings: dict | None = None) -> None:
        from app.db import Conflict

        self.Conflict = Conflict
        self.conn = type("NullConn", (), {"commit": lambda self: None, "rollback": lambda self: None})()
        self.users = {}
        for i, (email, name, role, outlet) in enumerate(SEED_USERS, 1):
            self.users[i] = {"user_id": i, "email": email, "full_name": name, "role": role, "outlet_id": outlet,
                             "password_hash": None, "is_active": False, "failed_attempts": 0, "locked_until": None,
                             "last_login_at": None}
        self.files: list[dict] = []
        self.events: list[dict] = []
        self._settings = {"max_upload_files": "500", "max_upload_mb_total": "1024", "max_file_mb": "10",
                          "min_file_bytes": "2048", "max_pdf_pages": "30", "min_image_width_px": "500",
                          "max_image_megapixels": "50", **(settings or {})}

    # settings / reference
    def settings(self):
        return dict(self._settings)

    def outlets(self):
        return copy.deepcopy(OUTLETS)

    # users
    def user_by_email(self, email):
        return next((dict(u) for u in self.users.values() if u["email"] == email), None)

    def user_by_id(self, user_id):
        u = self.users.get(user_id)
        return dict(u) if u else None

    def list_users(self):
        return [{**u, "has_password": 1 if u["password_hash"] else 0} for u in self.users.values()]

    def record_failed_login(self, user_id, max_attempts, lock_minutes):
        u = self.users[user_id]
        u["failed_attempts"] += 1
        if u["failed_attempts"] >= max_attempts:
            u["locked_until"] = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=lock_minutes)
        return {"failed_attempts": u["failed_attempts"], "locked_until": u["locked_until"]}

    def record_login_ok(self, user_id):
        u = self.users[user_id]
        u.update(failed_attempts=0, locked_until=None, last_login_at=datetime.now(timezone.utc).replace(tzinfo=None))

    def set_password(self, user_id, password_hash, by_admin=False):
        from datetime import datetime
        self.users[user_id].update(password_hash=password_hash, is_active=True, failed_attempts=0, locked_until=None,
                                   password_changed_at=None if by_admin else datetime(2026, 12, 1))

    def create_user(self, email, full_name, role, outlet_id, password_hash):
        if any(u["email"] == email for u in self.users.values()):
            raise self.Conflict("email already used")
        i = max(self.users) + 1
        self.users[i] = {"user_id": i, "email": email, "full_name": full_name, "role": role, "outlet_id": outlet_id,
                         "password_hash": password_hash, "is_active": True, "failed_attempts": 0, "locked_until": None,
                         "last_login_at": None, "password_changed_at": None}
        return i

    def update_user(self, user_id, full_name, email):
        if email and any(u["email"] == email and u["user_id"] != user_id for u in self.users.values()):
            raise self.Conflict("email already used")
        if full_name:
            self.users[user_id]["full_name"] = full_name
        if email:
            self.users[user_id]["email"] = email

    def user_events(self, user_id, actions, minutes):
        out = [{"event_id": n, "action": e["action"], "new": e.get("new") or {}}
               for n, e in enumerate(self.events) if e["entity"] == "user" and str(e["entity_id"]) == str(user_id)
               and e["action"] in actions]
        return list(reversed(out))

    def set_active(self, user_id, active):
        u = self.users[user_id]
        if active and not u["password_hash"]:
            return
        u["is_active"] = active

    def unlock(self, user_id):
        self.users[user_id].update(failed_attempts=0, locked_until=None)

    def audit(self, actor_type, actor_id, action, outcome="ok", entity=None, entity_id=None, new=None, old=None):
        self.events.append({"actor_type": actor_type, "actor_id": str(actor_id), "action": action, "outcome": outcome,
                            "entity": entity, "entity_id": entity_id, "new": new})

    # files
    def _live(self, f):
        return f["processing_status"] != "upload_failed"

    def file_in_outlet(self, outlet_id, sha256):
        for f in self.files:
            if f["outlet_id"] == outlet_id and f["sha256"] == sha256 and f["gate_status"] in ("accepted", "cross_outlet_copy") and self._live(f):
                return dict(f)
        return None

    def original_by_hash(self, sha256):
        return next((dict(f) for f in self.files if f["sha256"] == sha256 and f["gate_status"] == "accepted" and self._live(f)), None)

    def insert_file(self, **f):
        row = {"copy_of_file_id": None, "page_count": None, "converted_from": None, "status_reason": None,
               "reject_reason": None, "mime_type": None, "blob_path": None, "received_at": None, **f}
        sha, outlet = row.get("sha256"), row["outlet_id"]
        if row["gate_status"] == "accepted" and self.original_by_hash(sha):
            raise self.Conflict("UX_files_one_original_per_hash")
        if row["gate_status"] in ("accepted", "cross_outlet_copy") and self.file_in_outlet(outlet, sha):
            raise self.Conflict("UX_files_outlet_hash")
        row["file_id"] = len(self.files) + 1
        row["file_code"] = f"F-{row['file_id']:06d}"
        row["created_at"] = datetime.now(timezone.utc).replace(tzinfo=None)
        self.files.append(row)
        return {"file_id": row["file_id"], "file_code": row["file_code"], "created_at": row["created_at"]}

    def mark_received(self, file_id, blob_path, processing_status):
        f = self.files[file_id - 1]
        if f["processing_status"] == "receiving":
            f.update(blob_path=blob_path, processing_status=processing_status, received_at=datetime.now(timezone.utc).replace(tzinfo=None))

    def mark_upload_failed(self, file_id, reason):
        self.files[file_id - 1].update(processing_status="upload_failed", status_reason=reason)

    def upload_totals(self, upload_code):
        rows = [f for f in self.files if f["upload_code"] == upload_code]
        if not rows:
            return {"files": 0, "bytes": 0, "first_user": None, "last_user": None, "outlet_id": None}
        users = [f["uploaded_by"] for f in rows]
        return {"files": len(rows), "bytes": sum(f["size_bytes"] or 0 for f in rows), "first_user": min(users),
                "last_user": max(users), "outlet_id": min(f["outlet_id"] for f in rows)}

    def recent_files(self, outlet_id, limit):
        rows = [f for f in self.files if not outlet_id or f["outlet_id"] == outlet_id]
        return [dict(f) for f in reversed(rows)][:limit]

    def file_by_id(self, file_id):
        return dict(self.files[file_id - 1]) if 0 < file_id <= len(self.files) else None


class FakeStore:
    def __init__(self, fail_blob: bool = False) -> None:
        self.blobs: dict[str, tuple[bytes, str, dict]] = {}
        self.messages: list[dict] = []
        self.payment_messages: list[dict] = []
        self.outputs: dict[str, bytes] = {}
        self.fail_blob = fail_blob

    def blob_url(self, path):
        return f"https://acct.blob.core.windows.net/documents/{path}"

    def put_original(self, path, data, content_type, metadata):
        if self.fail_blob:
            raise ConnectionError("storage down")
        if path in self.blobs:
            raise FileExistsError(path)
        self.blobs[path] = (data, content_type, metadata)

    def send(self, message):
        self.messages.append(message)

    def send_payment_run(self, message):
        self.payment_messages.append(message)

    def list_outputs(self):
        return [{"name": k, "size": len(v), "last_modified": "2026-12-21T06:00:00+00:00"} for k, v in self.outputs.items()]

    def read(self, container, path):
        if container == "documents":
            return self.blobs.get(path, (None,))[0]
        return self.outputs.get(path)
