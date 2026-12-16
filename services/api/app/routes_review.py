"""Review routes (Phase 7). Owner: P4 (docs/WORK_PLAN.md); data rules from P2's books functions.

Routes to add here (docs/CONTRACT.md §2): GET /review/items, GET /documents/{code},
GET /files/{code}/content, POST /review/items/{id}/resolve, POST /invoices/{id}/hold|release.
Writes only through uc3common.books (never SQL INSERT/UPDATE in this file).
"""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["review"])
