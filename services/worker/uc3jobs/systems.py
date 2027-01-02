"""Clients for the group's accounting and stock systems (the mock APIs in services/mock).

Agents read suppliers and deliveries through these, as they would from real systems. Bank details are
never passed on to the model (strip_bank).
"""
from __future__ import annotations

import requests

BANK_FIELDS = ("iban", "bic", "bank_name", "account_name", "bank_effective_from", "bank_verified_on")


def strip_bank(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in BANK_FIELDS}


class Systems:
    def __init__(self, settings, session: requests.Session | None = None) -> None:
        self.acc = settings.mock_accounting_url.rstrip("/")
        self.stock = settings.mock_stock_url.rstrip("/")
        self.http = session or requests.Session()

    def _get(self, url: str, **params):
        resp = self.http.get(url, params={k: v for k, v in params.items() if v is not None}, timeout=20)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    def match_supplier(self, name: str) -> list[dict]:
        return [strip_bank(s) for s in (self._get(f"{self.acc}/suppliers/match", name=name[:200]) or [])]

    def supplier_by_trn(self, trn: str) -> dict | None:
        trn = "".join(ch for ch in (trn or "") if ch.isdigit())
        if len(trn) != 15:
            return None
        s = self._get(f"{self.acc}/suppliers/by-trn/{trn}")
        return None if s is None else strip_bank(s)

    def supplier(self, supplier_id: str) -> dict | None:
        s = self._get(f"{self.acc}/suppliers/{supplier_id}")
        return None if s is None else strip_bank(s)

    def grns(self, supplier_id: str | None = None, outlet_id: str | None = None, date_from: str | None = None,
             date_to: str | None = None) -> list[dict]:
        return self._get(f"{self.stock}/grns", supplier_id=supplier_id, outlet_id=outlet_id,
                         **{"from": date_from, "to": date_to}) or []
