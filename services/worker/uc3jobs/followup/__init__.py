"""Follow-up job (every 15 minutes). Owners: P1 (housekeeping) and P3 (close-out, reminders).

Entry point: `python -m uc3jobs followup` → run(settings). Placeholder until Phases 6/9 are merged.
Planned modules: housekeeping.py (P1: stuck uploads, re-queue missed files), closeout.py (P3: post
payments after mark-paid, archive), reminders.py (P3: approval / download / mark-paid reminders).
"""
from __future__ import annotations


def run(settings) -> int:
    from ..hello import followup

    return followup(settings)
