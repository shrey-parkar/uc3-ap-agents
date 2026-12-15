"""Writing agent runs and audit rows (agents may only insert into agent.* and audit.*)."""
from __future__ import annotations

import json
from decimal import Decimal


def start_run(conn, agent: str, trigger_kind: str) -> int:
    row = conn.cursor().execute(
        "INSERT INTO agent.runs (agent, trigger_kind) OUTPUT INSERTED.run_id VALUES (?, ?)",
        agent, trigger_kind,
    ).fetchone()
    conn.commit()
    return int(row[0])


def finish_run(conn, run_id: int, status: str, tokens_in: int = 0, tokens_out: int = 0,
               cost_inr: Decimal = Decimal("0"), di_pages: int = 0, error: str | None = None) -> None:
    conn.cursor().execute(
        "UPDATE agent.runs SET status = ?, tokens_in = ?, tokens_out = ?, cost_inr = ?, di_pages = ?,"
        " error_text = ?, finished_at = SYSUTCDATETIME() WHERE run_id = ?",
        status, tokens_in, tokens_out, cost_inr, di_pages, (error or None) and error[:2000], run_id,
    )
    conn.commit()


def model_call(conn, run_id: int, node: str, deployment: str, tokens_in: int, tokens_cached: int,
               tokens_out: int, cost_inr: Decimal, latency_ms: int, outcome: str = "ok") -> None:
    conn.cursor().execute(
        "INSERT INTO audit.model_calls (run_id, node_name, deployment, tokens_in, tokens_cached, tokens_out,"
        " cost_inr, latency_ms, outcome) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        run_id, node, deployment, tokens_in, tokens_cached, tokens_out, cost_inr, latency_ms, outcome,
    )
    conn.commit()


def event(conn, actor_id: str, action: str, outcome: str = "ok", object_type: str | None = None,
          object_id: str | None = None, details: dict | None = None, actor_type: str = "agent") -> None:
    conn.cursor().execute(
        "INSERT INTO audit.events (actor_type, actor_id, action, object_type, object_id, outcome, details_json)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        actor_type, actor_id, action, object_type, object_id, outcome,
        json.dumps(details, default=str) if details else None,
    )
    conn.commit()
