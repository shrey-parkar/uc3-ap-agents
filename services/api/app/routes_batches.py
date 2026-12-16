"""Payment-run routes (Phase 9). Owner: P4 (docs/WORK_PLAN.md); data rules from P3's books functions.

Routes to add here (docs/CONTRACT.md §4): GET /batches/current, GET /batches/{id},
POST /batches/{id}/approve, POST /batches/{id}/reject, GET /batches/{id}/bank-file,
GET /batches/{id}/files/{name}, POST /batches/{id}/mark-paid, POST /batches/run-now.
Writes only through uc3common.books (never SQL INSERT/UPDATE in this file).
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["batches"])
