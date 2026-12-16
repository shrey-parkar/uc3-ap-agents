"""Invoice Agent (Phase 6). Owner: P2 (docs/WORK_PLAN.md).

Entry point: `python -m uc3jobs invoice-agent` → run(settings). Until Phase 6 is merged it runs the
Phase 5 placeholder, which reads queue messages and logs them (files stay 'queued').
Planned modules (create them in this folder): graph.py (LangGraph), nodes/ (read, split, extract,
check, match, flag, book, outputs), prompts/, tools.py, excel.py — see docs/WORK_PLAN.md.
"""
from __future__ import annotations


def run(settings) -> int:
    from ..hello import invoice_agent

    return invoice_agent(settings)
