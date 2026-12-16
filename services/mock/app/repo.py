"""Read-only queries of the mock accounting and mock stock systems (parameterised SQL only)."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal

from uc3common.settings import get_settings

OPEN_STATUSES = ("open", "on_hold", "in_batch", "partially_paid")


def plain(value):
    """JSON-safe values: money stays exact (string), dates become ISO text."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


class MockRepo:
    def __init__(self, conn) -> None:
        self.conn = conn

    def rows(self, sql: str, *params) -> list[dict]:
        cur = self.conn.cursor()
        cur.execute(sql, *params)
        cols = [c[0] for c in cur.description]
        return [{k: plain(v) for k, v in zip(cols, r)} for r in cur.fetchall()]

    # ------------------------------------------------------------ accounting
    def suppliers(self) -> list[dict]:
        return self.rows("SELECT supplier_id, name_en, name_ar, category, trn, terms_text, terms_reading, invoice_prefix, "
                         "currency, is_active FROM accounting.suppliers ORDER BY supplier_id")

    def supplier(self, supplier_id: str) -> dict | None:
        rows = self.rows("SELECT supplier_id, name_en, name_ar, category, trn, terms_text, terms_reading, terms_decided_at, "
                         "invoice_prefix, currency, bank_name, account_name, iban, bic, bank_effective_from, bank_verified_on, "
                         "is_active FROM accounting.suppliers WHERE supplier_id = ?", supplier_id)
        if not rows:
            return None
        s = rows[0]
        s["aliases"] = [r["alias"] for r in self.rows(
            "SELECT alias FROM accounting.supplier_aliases WHERE supplier_id = ? ORDER BY alias", supplier_id)]
        return s

    def supplier_by_trn(self, trn: str) -> dict | None:
        rows = self.rows("SELECT supplier_id FROM accounting.suppliers WHERE trn = ?", trn)
        return self.supplier(rows[0]["supplier_id"]) if rows else None

    def match_name(self, name: str) -> list[dict]:
        """Exact matches on the English or Arabic name or an alias (case ignored by the collation)."""
        return self.rows(
            "SELECT DISTINCT s.supplier_id, s.name_en, s.trn FROM accounting.suppliers s "
            "LEFT JOIN accounting.supplier_aliases a ON a.supplier_id = s.supplier_id "
            "WHERE s.name_en = ? OR s.name_ar = ? OR a.alias = ?", name, name, name)

    def invoices(self, supplier_id: str, only_open: bool) -> list[dict]:
        where = f" AND status IN ({', '.join('?' for _ in OPEN_STATUSES)})" if only_open else ""
        params = (supplier_id, *OPEN_STATUSES) if only_open else (supplier_id,)
        return self.rows("SELECT invoice_id, outlet_id, supplier_id, doc_type, invoice_number, invoice_number_norm, "
                         "invoice_date, due_date, subtotal, vat_amount, total, amount_settled, total - amount_settled AS balance, "
                         "status, hold_reason, in_batch_version_id, source FROM accounting.invoices WHERE supplier_id = ?"
                         + where + " ORDER BY invoice_date, invoice_id", *params)

    def invoice_by_number(self, supplier_id: str, number_norm: str) -> list[dict]:
        return self.rows("SELECT invoice_id, doc_type, invoice_number, invoice_date, total, status FROM accounting.invoices "
                         "WHERE supplier_id = ? AND invoice_number_norm = ?", supplier_id, number_norm)

    def payments(self, supplier_id: str) -> list[dict]:
        pays = self.rows("SELECT payment_id, payment_date, amount, iban_used, bank_reference, status, batch_version_id "
                         "FROM accounting.payments WHERE supplier_id = ? ORDER BY payment_date, payment_id", supplier_id)
        allocs = self.rows("SELECT a.payment_id, a.invoice_id, a.amount, a.status FROM accounting.allocations a "
                           "JOIN accounting.payments p ON p.payment_id = a.payment_id WHERE p.supplier_id = ?", supplier_id)
        for p in pays:
            p["allocations"] = [a for a in allocs if a["payment_id"] == p["payment_id"]]
        return pays

    # ------------------------------------------------------------ stock
    def grns(self, supplier_id: str | None, outlet_id: str | None, date_from: str | None, date_to: str | None) -> list[dict]:
        where, params = [], []
        for col, op, val in (("supplier_id", "=", supplier_id), ("outlet_id", "=", outlet_id),
                             ("received_date", ">=", date_from), ("received_date", "<=", date_to)):
            if val:
                where.append(f"{col} {op} ?")
                params.append(val)
        lines = self.rows("SELECT grn_number, line_no, outlet_id, supplier_id, received_date, kind, delivery_note_no, "
                          "supplier_invoice_ref, received_by, item_description, quantity, unit, agreed_unit_price, net_amount "
                          "FROM stock.goods_received_lines" + (" WHERE " + " AND ".join(where) if where else "")
                          + " ORDER BY received_date, grn_number, line_no", *params)
        return group_grns(lines)


def group_grns(lines: list[dict]) -> list[dict]:
    """One GRN per delivery: the header fields once, then its lines."""
    out: dict[str, dict] = {}
    header = ("grn_number", "outlet_id", "supplier_id", "received_date", "kind", "delivery_note_no",
              "supplier_invoice_ref", "received_by")
    for line in lines:
        g = out.setdefault(line["grn_number"], {**{k: line[k] for k in header}, "lines": []})
        g["lines"].append({k: v for k, v in line.items() if k not in header})
    return list(out.values())


def get_repo() -> Iterator[MockRepo]:
    from uc3common.sql import connect

    conn = connect(get_settings())
    try:
        yield MockRepo(conn)
    finally:
        conn.close()
