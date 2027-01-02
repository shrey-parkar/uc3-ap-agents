"""Database access for ap-api. Every query is parameterised (never string-built from input).

`Repo` is the only place that knows table and column names. Tests replace it with an in-memory
fake (tests/fakes.py), so route and intake logic is tested without a database.
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime

from uc3common.settings import get_settings


class Conflict(Exception):
    """A unique index or constraint refused the row (e.g. two outlets claimed the same file)."""


def _is_unique_violation(exc: Exception) -> bool:
    text = str(exc)
    return any(code in text for code in ("2601", "2627"))  # duplicate key in unique index / constraint


class Repo:
    def __init__(self, conn) -> None:
        self.conn = conn

    # ------------------------------------------------------------ low level
    def _rows(self, sql: str, *params) -> list[dict]:
        cur = self.conn.cursor()
        cur.execute(sql, *params)
        if cur.description is None:
            return []
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def _one(self, sql: str, *params) -> dict | None:
        rows = self._rows(sql, *params)
        return rows[0] if rows else None

    def _run(self, sql: str, *params) -> int:
        cur = self.conn.cursor()
        try:
            cur.execute(sql, *params)
        except Exception as exc:
            self.conn.rollback()
            if _is_unique_violation(exc):
                raise Conflict(str(exc)[:200]) from exc
            raise
        count = cur.rowcount
        self.conn.commit()
        return count

    # ------------------------------------------------------------ settings and reference data
    def settings(self) -> dict[str, str]:
        return {r["setting_key"]: r["value"] for r in self._rows("SELECT setting_key, value FROM core.settings")}

    def outlets(self) -> list[dict]:
        return self._rows("SELECT outlet_id, outlet_code, name_en, name_ar, emirate, area FROM core.outlets "
                          "WHERE is_active = 1 ORDER BY outlet_id")

    # ------------------------------------------------------------ users
    _USER_COLS = ("u.user_id, u.email, u.full_name, u.role, u.outlet_id, u.password_hash, u.is_active, u.failed_attempts, "
                  "u.locked_until, u.last_login_at, u.password_changed_at, o.name_en AS outlet_name")
    _USER_FROM = "core.users u LEFT JOIN core.outlets o ON o.outlet_id = u.outlet_id"

    def user_by_email(self, email: str) -> dict | None:
        return self._one(f"SELECT {self._USER_COLS} FROM {self._USER_FROM} WHERE u.email = ?", email)

    def user_by_id(self, user_id: int) -> dict | None:
        return self._one(f"SELECT {self._USER_COLS} FROM {self._USER_FROM} WHERE u.user_id = ?", user_id)

    def list_users(self) -> list[dict]:
        return self._rows("SELECT u.user_id, u.email, u.full_name, u.role, u.outlet_id, o.name_en AS outlet_name, "
                          "u.is_active, u.failed_attempts, u.locked_until, u.last_login_at, u.password_changed_at, "
                          "CASE WHEN u.password_hash IS NULL THEN 0 ELSE 1 END AS has_password "
                          "FROM core.users u LEFT JOIN core.outlets o ON o.outlet_id = u.outlet_id "
                          "ORDER BY CASE u.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 WHEN 'accountant' THEN 2 ELSE 3 END, "
                          "u.outlet_id, u.full_name")

    def record_failed_login(self, user_id: int, max_attempts: int, lock_minutes: int) -> dict:
        """Count the failure atomically; lock the account when it reaches max_attempts."""
        row = self._one(
            "UPDATE core.users SET failed_attempts = failed_attempts + 1, "
            "locked_until = CASE WHEN failed_attempts + 1 >= ? THEN DATEADD(minute, ?, SYSUTCDATETIME()) ELSE locked_until END "
            "OUTPUT inserted.failed_attempts, inserted.locked_until WHERE user_id = ?",
            max_attempts, lock_minutes, user_id)
        self.conn.commit()
        return row or {"failed_attempts": 0, "locked_until": None}

    def record_login_ok(self, user_id: int) -> None:
        self._run("UPDATE core.users SET failed_attempts = 0, locked_until = NULL, last_login_at = SYSUTCDATETIME() "
                  "WHERE user_id = ?", user_id)

    def set_password(self, user_id: int, password_hash: str, by_admin: bool = False) -> None:
        """by_admin: a password the admin gave out. password_changed_at is then left empty, which means the
        user must choose their own password at the next sign-in (no new column needed)."""
        self._run("UPDATE core.users SET password_hash = ?, is_active = 1, failed_attempts = 0, locked_until = NULL, "
                  "password_changed_at = CASE WHEN ? = 1 THEN NULL ELSE SYSUTCDATETIME() END WHERE user_id = ?",
                  password_hash, 1 if by_admin else 0, user_id)

    def create_user(self, email: str, full_name: str, role: str, outlet_id: str | None, password_hash: str) -> int:
        cur = self.conn.cursor()
        try:
            cur.execute("INSERT INTO core.users (email, full_name, role, outlet_id, password_hash, is_active) "
                        "OUTPUT inserted.user_id VALUES (?, ?, ?, ?, ?, 1)", email, full_name, role, outlet_id, password_hash)
            uid = int(cur.fetchone()[0])
            self.conn.commit()
            return uid
        except Exception as exc:
            self.conn.rollback()
            if _is_unique_violation(exc):
                raise Conflict("email already used") from exc
            raise

    def update_user(self, user_id: int, full_name: str | None, email: str | None) -> None:
        if full_name:
            self._run("UPDATE core.users SET full_name = ? WHERE user_id = ?", full_name, user_id)
        if email:
            self._run("UPDATE core.users SET email = ? WHERE user_id = ?", email, user_id)

    def user_events(self, user_id: int, actions: tuple, minutes: int) -> list[dict]:
        """This user's recent audit rows of these kinds, newest first (sign-in codes and their tries)."""
        marks = ", ".join("?" for _ in actions)
        rows = self._rows(f"SELECT a.event_id, a.action, a.occurred_at, a.new_json FROM audit.audit_events a "
                          f"WHERE a.entity = 'user' AND a.entity_id = ? AND a.action IN ({marks}) "
                          f"AND a.occurred_at > DATEADD(minute, ?, SYSUTCDATETIME()) ORDER BY a.event_id DESC",
                          str(user_id), *actions, -int(minutes))
        for r in rows:
            r["new"] = json.loads(r["new_json"]) if r.get("new_json") else {}
        return rows

    def rows(self, sql: str, *params) -> list[dict]:
        return self._rows(sql, *params)


    def set_active(self, user_id: int, active: bool) -> None:
        self._run("UPDATE core.users SET is_active = ? WHERE user_id = ? AND (? = 0 OR password_hash IS NOT NULL)",
                  1 if active else 0, user_id, 1 if active else 0)

    def unlock(self, user_id: int) -> None:
        self._run("UPDATE core.users SET failed_attempts = 0, locked_until = NULL WHERE user_id = ?", user_id)

    # ------------------------------------------------------------ audit (append-only)
    def audit(self, actor_type: str, actor_id: str, action: str, outcome: str = "ok", entity: str | None = None,
              entity_id: str | None = None, new: dict | None = None, old: dict | None = None) -> None:
        self._run(
            "INSERT INTO audit.audit_events (actor_type, actor_id, action, entity, entity_id, outcome, old_json, new_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            actor_type, str(actor_id)[:50], action[:60], entity, None if entity_id is None else str(entity_id)[:60],
            outcome, json.dumps(old, default=str) if old else None, json.dumps(new, default=str) if new else None)

    # ------------------------------------------------------------ intake.files
    _FILE_COLS = ("file_id, file_code, upload_code, outlet_id, uploaded_by, original_name, mime_type, size_bytes, sha256, "
                  "gate_status, reject_reason, copy_of_file_id, blob_path, page_count, converted_from, processing_status, "
                  "status_reason, created_at, received_at")

    def file_in_outlet(self, outlet_id: str, sha256: str) -> dict | None:
        """The file this outlet already holds with this content (original or copy), if any."""
        return self._one(f"SELECT TOP 1 {self._FILE_COLS} FROM intake.files WHERE outlet_id = ? AND sha256 = ? "
                         "AND gate_status IN ('accepted', 'cross_outlet_copy') AND processing_status <> 'upload_failed' "
                         "ORDER BY file_id", outlet_id, sha256)

    def original_by_hash(self, sha256: str) -> dict | None:
        return self._one(f"SELECT TOP 1 {self._FILE_COLS} FROM intake.files WHERE sha256 = ? AND gate_status = 'accepted' "
                         "AND processing_status <> 'upload_failed' ORDER BY file_id", sha256)

    def insert_file(self, **f) -> dict:
        """Insert one intake.files row; raises Conflict if the unique hash claim is already taken."""
        cols = ["upload_code", "outlet_id", "uploaded_by", "original_name", "mime_type", "size_bytes", "sha256",
                "gate_status", "reject_reason", "copy_of_file_id", "page_count", "converted_from", "processing_status",
                "status_reason"]
        cur = self.conn.cursor()
        try:
            cur.execute(f"INSERT INTO intake.files ({', '.join(cols)}) OUTPUT inserted.file_id, inserted.file_code, "
                        f"inserted.created_at VALUES ({', '.join('?' for _ in cols)})", *[f.get(c) for c in cols])
            row = cur.fetchone()
            self.conn.commit()
        except Exception as exc:
            self.conn.rollback()
            if _is_unique_violation(exc):
                raise Conflict("file already claimed") from exc
            raise
        return {"file_id": int(row[0]), "file_code": row[1], "created_at": row[2]}

    def mark_received(self, file_id: int, blob_path: str, processing_status: str) -> None:
        self._run("UPDATE intake.files SET blob_path = ?, processing_status = ?, received_at = SYSUTCDATETIME(), "
                  "updated_at = SYSUTCDATETIME() WHERE file_id = ? AND processing_status = 'receiving'",
                  blob_path, processing_status, file_id)

    def mark_upload_failed(self, file_id: int, reason: str) -> None:
        self._run("UPDATE intake.files SET processing_status = 'upload_failed', status_reason = ?, "
                  "updated_at = SYSUTCDATETIME() WHERE file_id = ?", reason[:400], file_id)

    def upload_totals(self, upload_code: str) -> dict:
        row = self._one("SELECT COUNT(*) AS files, COALESCE(SUM(size_bytes), 0) AS bytes, MIN(uploaded_by) AS first_user, "
                        "MAX(uploaded_by) AS last_user, MIN(outlet_id) AS outlet_id FROM intake.files WHERE upload_code = ?",
                        upload_code)
        return row or {"files": 0, "bytes": 0, "first_user": None, "last_user": None, "outlet_id": None}

    def recent_files(self, outlet_id: str | None, limit: int) -> list[dict]:
        where, params = ("WHERE outlet_id = ?", [outlet_id]) if outlet_id else ("", [])
        open_items = ("(SELECT COUNT(*) FROM workflow.review_items r JOIN intake.documents d ON d.document_id = r.document_id"
                      " WHERE d.file_id = intake.files.file_id AND r.status = 'open') AS open_items")
        reviewed_by = ("(SELECT TOP 1 u.full_name FROM workflow.review_items r JOIN intake.documents d"
                       " ON d.document_id = r.document_id JOIN core.users u ON u.user_id = r.resolved_by"
                       " WHERE d.file_id = intake.files.file_id AND r.status = 'resolved'"
                       " ORDER BY r.resolved_at DESC) AS reviewed_by")
        return self._rows(f"SELECT TOP {int(limit)} {self._FILE_COLS}, {open_items}, {reviewed_by} FROM intake.files "
                          f"{where} ORDER BY file_id DESC", *params)

    def file_by_id(self, file_id: int) -> dict | None:
        return self._one(f"SELECT {self._FILE_COLS} FROM intake.files WHERE file_id = ?", file_id)


def get_repo() -> Iterator[Repo]:
    """FastAPI dependency: one connection per request, closed afterwards."""
    from uc3common.sql import connect

    conn = connect(get_settings())
    try:
        yield Repo(conn)
    finally:
        conn.close()


def iso(value) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else value
