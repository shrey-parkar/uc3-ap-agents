"""Shared helpers for books.*: one transaction per business action, status-move checks, audit rows.
Owner: P1. Status moves come from status_machines.json (a copy of data/master/status_machines.json,
kept identical by tests/test_scaffold_phase6.py)."""
from __future__ import annotations

import json
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path


class InvalidMove(ValueError):
    """A status change that data/master/status_machines.json does not allow."""


class Refused(ValueError):
    """A business rule refused the action (message is safe to show to the user)."""


@lru_cache(maxsize=1)
def machines() -> dict:
    return json.loads((Path(__file__).with_name("status_machines.json")).read_text(encoding="utf-8"))["machines"]


def allowed_moves(machine: str) -> set[tuple[str, str]]:
    """machine: 'intake.files.processing_status', 'intake.documents.status',
    'accounting.invoices.status' or 'workflow.batch_versions.status'."""
    return {(t["from"], t["to"]) for t in machines()[machine]["transitions"]}


def check_move(machine: str, old: str, new: str) -> None:
    if old == new:
        return
    if (old, new) not in allowed_moves(machine):
        raise InvalidMove(f"{machine}: {old} → {new} is not an allowed move")


@contextmanager
def transaction(conn):
    """Commit when the block ends normally, roll back on any error."""
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def audit(conn, actor_type: str, actor_id: str, action: str, *, outcome: str = "ok", entity: str | None = None,
          entity_id: str | None = None, old: dict | None = None, new: dict | None = None,
          dedupe_key: str | None = None) -> None:
    """Append one audit row inside the caller's transaction. Action names: docs/CONTRACT.md §5."""
    conn.cursor().execute(
        "INSERT INTO audit.audit_events (actor_type, actor_id, action, entity, entity_id, outcome, old_json, new_json,"
        " dedupe_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        actor_type, str(actor_id)[:50], action[:60], entity, None if entity_id is None else str(entity_id)[:60], outcome,
        json.dumps(old, default=str, ensure_ascii=False) if old else None,
        json.dumps(new, default=str, ensure_ascii=False) if new else None, dedupe_key)


def move_status(conn, table: str, key_col: str, key, machine: str, new: str, extra_sql: str = "",
                extra_params: tuple = ()) -> str:
    """Read the current status with an update lock, check the move, write it. Returns the old status."""
    status_col = machine.rsplit(".", 1)[1]
    cur = conn.cursor()
    row = cur.execute(f"SELECT {status_col} FROM {table} WITH (UPDLOCK, ROWLOCK) WHERE {key_col} = ?", key).fetchone()
    if row is None:
        raise Refused(f"{table} {key} not found")
    old = row[0]
    check_move(machine, old, new)
    cur.execute(f"UPDATE {table} SET {status_col} = ?{extra_sql} WHERE {key_col} = ?", new, *extra_params, key)
    return old
