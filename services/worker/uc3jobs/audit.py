"""Writing agent runs, agent calls and audit rows (agents may only insert into agent.* and audit.*).

20-table design: agent.agent_runs, agent.agent_calls (model AND tool calls), audit.audit_events.
"""
from __future__ import annotations

import json
from decimal import Decimal


def _json(value) -> str | None:
    return json.dumps(value, default=str, ensure_ascii=False) if value else None


def start_run(conn, agent: str, trigger_kind: str, file_id: int | None = None,
              batch_version_id: int | None = None) -> int:
    row = conn.cursor().execute(
        "INSERT INTO agent.agent_runs (agent, trigger_kind, file_id, batch_version_id)"
        " OUTPUT INSERTED.run_id VALUES (?, ?, ?, ?)",
        agent, trigger_kind, file_id, batch_version_id,
    ).fetchone()
    conn.commit()
    return int(row[0])


def checkpoint(conn, run_id: int, step: str, state: dict) -> None:
    """Save the latest LangGraph state so a retried run resumes after `step`."""
    conn.cursor().execute(
        "UPDATE agent.agent_runs SET checkpoint_step = ?, checkpoint_json = ? WHERE run_id = ?",
        step, _json(state), run_id,
    )
    conn.commit()


def finish_run(conn, run_id: int, status: str, tokens_in: int = 0, tokens_out: int = 0,
               cost_inr: Decimal = Decimal("0"), di_pages: int = 0, error: str | None = None) -> None:
    conn.cursor().execute(
        "UPDATE agent.agent_runs SET status = ?, tokens_in = ?, tokens_out = ?, cost_inr = ?, di_pages = ?,"
        " error_text = ?, finished_at = SYSUTCDATETIME() WHERE run_id = ?",
        status, tokens_in, tokens_out, cost_inr, di_pages, (error or None) and error[:2000], run_id,
    )
    conn.commit()


def model_call(conn, run_id: int, node: str, deployment: str, tokens_in: int, tokens_cached: int,
               tokens_out: int, cost_inr: Decimal, latency_ms: int, outcome: str = "ok",
               role: str = "worker") -> None:
    """One model call. role is 'worker' (does the task) or 'checker' (the second-model check)."""
    conn.cursor().execute(
        "INSERT INTO agent.agent_calls (run_id, kind, name, node_name, call_role, tokens_in, tokens_cached,"
        " tokens_out, cost_inr, latency_ms, outcome) VALUES (?, 'model', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        run_id, deployment, node, role, tokens_in, tokens_cached, tokens_out, cost_inr, latency_ms, outcome,
    )
    conn.commit()


def tool_call(conn, run_id: int, node: str, tool: str, arguments: dict | None, result: dict | None,
              latency_ms: int, outcome: str = "ok", cost_inr: Decimal = Decimal("0")) -> None:
    """One tool call (calc, add_days, di_analyze ...). Never pass secrets or whole documents."""
    conn.cursor().execute(
        "INSERT INTO agent.agent_calls (run_id, kind, name, node_name, call_role, input_json, output_json,"
        " cost_inr, latency_ms, outcome) VALUES (?, 'tool', ?, ?, 'tool', ?, ?, ?, ?, ?)",
        run_id, tool, node, _json(arguments), _json(result), cost_inr, latency_ms, outcome,
    )
    conn.commit()


def event(conn, actor_id: str, action: str, outcome: str = "ok", entity: str | None = None,
          entity_id: str | None = None, new: dict | None = None, old: dict | None = None,
          actor_type: str = "agent", dedupe_key: str | None = None) -> None:
    """Append one audit row. outcome is 'ok', 'denied' or 'error'."""
    conn.cursor().execute(
        "INSERT INTO audit.audit_events (actor_type, actor_id, action, entity, entity_id, outcome,"
        " old_json, new_json, dedupe_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        actor_type, actor_id, action, entity, entity_id, outcome, _json(old), _json(new), dedupe_key,
    )
    conn.commit()
