"""Turn Document Intelligence results into compact text for the model and field confidences for the checks."""
from __future__ import annotations

MAX_PAGE_CHARS = 3500

# Our extraction field → Document Intelligence field (prebuilt-invoice / prebuilt-receipt)
INVOICE_FIELDS = {
    "supplier.name_as_printed": "VendorName", "supplier.trn": "VendorTaxId", "document.number": "InvoiceId",
    "document.date": "InvoiceDate", "amounts.subtotal": "SubTotal", "amounts.vat": "TotalTax",
    "amounts.total": "InvoiceTotal", "document.addressed_to": "CustomerName",
}
RECEIPT_FIELDS = {
    "supplier.name_as_printed": "MerchantName", "document.date": "TransactionDate", "amounts.subtotal": "Subtotal",
    "amounts.vat": "TotalTax", "amounts.total": "Total", "document.number": "ReceiptNumber",
}


def page_texts(result: dict) -> list[str]:
    """Text of every page, in reading order (lines)."""
    out = []
    for page in result.get("pages", []):
        text = "\n".join(line.get("content", "") for line in page.get("lines", []))
        out.append(text[:MAX_PAGE_CHARS])
    return out


def _value(f: dict):
    if f is None:
        return None
    t = f.get("type")
    if t == "currency":
        v = f.get("valueCurrency") or {}
        return {"amount": v.get("amount"), "currency": v.get("currencyCode")}
    if t == "array":
        return [_value(x) for x in f.get("valueArray", [])]
    if t == "object":
        return {k: _value(v) for k, v in (f.get("valueObject") or {}).items()}
    for key in ("valueString", "valueDate", "valueNumber", "valueInteger", "valueAddress", "valuePhoneNumber"):
        if key in f:
            v = f[key]
            return v if not isinstance(v, dict) else f.get("content")
    return f.get("content")


def fields_summary(result: dict) -> dict:
    """{field: {"value": ..., "confidence": 0.97}} of the first analysed document (invoice / receipt)."""
    docs = result.get("documents") or []
    if not docs:
        return {}
    out = {}
    for name, f in (docs[0].get("fields") or {}).items():
        if f is None:
            continue
        out[name] = {"value": _value(f), "confidence": f.get("confidence")}
    return out


def di_confidences(summary: dict, mapping: dict) -> dict:
    """Our field path → Document Intelligence confidence, for the fields DI found."""
    out = {}
    for ours, theirs in mapping.items():
        f = summary.get(theirs)
        if f and f.get("confidence") is not None:
            out[ours] = float(f["confidence"])
    return out


def tables_text(result: dict, limit: int = 6) -> list[list[list[str]]]:
    """Tables (rows of cell text) found by prebuilt-layout, for statements."""
    tables = []
    for t in (result.get("tables") or [])[:limit]:
        rows = [[""] * t.get("columnCount", 0) for _ in range(t.get("rowCount", 0))]
        for c in t.get("cells", []):
            r, k = c.get("rowIndex", 0), c.get("columnIndex", 0)
            if r < len(rows) and k < len(rows[r]):
                rows[r][k] = c.get("content", "")
        tables.append(rows)
    return tables
