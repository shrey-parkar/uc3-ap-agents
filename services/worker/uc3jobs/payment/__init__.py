"""Payment Agent (Phase 8). Owner: P3 (docs/WORK_PLAN.md).

Entry point: `python -m uc3jobs payment-agent` → run(settings). Placeholder until Phase 8 is merged.
Planned modules: graph.py, terms.py (due dates), select.py, reconcile.py, bankfile.py, pack.py
(approval pack PDF/XLSX), soa.py, recon_report.py, prompts/ — see docs/WORK_PLAN.md.
"""
from __future__ import annotations


def run(settings) -> int:
    from ..hello import payment_agent

    return payment_agent(settings)
