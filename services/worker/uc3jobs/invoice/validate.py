"""Validator code for one extracted document (no model, no database): the independent check of every
figure (ground rule 2), required fields, dates, currency and confidence. Code never corrects the model:
it compares and raises flags with the working, so a person sees both numbers."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from ..tools import money

PAYABLE = ("supplier_invoice", "credit_note", "petty_cash_receipt", "petty_cash_credit")
REQUIRED = {
    "supplier_invoice": ("supplier.name_as_printed", "document.number", "document.date", "amounts.total"),
    "credit_note": ("supplier.name_as_printed", "document.number", "document.date", "amounts.total"),
    "petty_cash_receipt": ("supplier.name_as_printed", "document.date", "amounts.total"),
    "petty_cash_credit": ("supplier.name_as_printed", "document.date", "amounts.total"),
    "supplier_statement": ("supplier.name_as_printed", "document.date"),
}
KEY_FIELDS = ("supplier.name_as_printed", "supplier.trn", "document.number", "document.date", "amounts.subtotal",
              "amounts.vat", "amounts.total")


@dataclass
class Flag:
    code: str
    reason: str
    details: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"code": self.code, "reason": self.reason, "details": self.details}


def get(extraction: dict, path: str):
    cur = extraction
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _dec(v) -> Decimal | None:
    try:
        return None if v in (None, "") else Decimal(str(v))
    except Exception:
        return None


def lines_to_net(extraction: dict, tolerance: Decimal, vat_rate: Decimal) -> str | None:
    """Some invoices print a net column and a VAT-inclusive Total column per line; a line amount read from the
    Total column makes every later check wrong (lines would not add to the subtotal, VAT would be charged on VAT).
    When the evidence on the document itself shows the amounts include VAT, they are turned back into net amounts
    (in place) and the reason is returned. Evidence, line by line: amount = quantity × unit price × (1 + rate);
    or for the whole invoice: the lines add to the printed subtotal × (1 + rate) and not to the subtotal."""
    lines = extraction.get("lines") or []
    if not lines:
        return None

    def rate(ln):
        r = _dec(ln.get("vat_rate"))
        return vat_rate if r is None else r

    amounts = [abs(_dec(ln.get("amount")) or Decimal("0")) for ln in lines]
    nets: list = []
    for ln, amt in zip(lines, amounts):
        q, p = _dec(ln.get("quantity")), _dec(ln.get("unit_price"))
        if q is None or p is None or rate(ln) == 0:
            nets = []
            break
        net = money(abs(q * p))
        if abs(amt - net) <= tolerance:            # this line is already net
            nets = []
            break
        if abs(amt - money(net * (1 + rate(ln)))) <= tolerance + Decimal("0.01"):
            nets.append(net)
        else:
            nets = []
            break
    how = "each line's amount equals quantity × unit price plus VAT"
    if not nets:
        subtotal = _dec((extraction.get("amounts") or {}).get("subtotal"))
        line_sum = sum(amounts, Decimal("0"))
        if subtotal is None or abs(line_sum - abs(subtotal)) <= tolerance:
            return None
        gross = money(abs(subtotal) * (1 + vat_rate))
        if abs(line_sum - gross) > tolerance * max(len(lines), 1) + Decimal("0.01"):
            return None
        nets = [money(a / (1 + rate(ln))) for ln, a in zip(lines, amounts)]
        # rounding each line can leave a cent or two; the last line takes it so the lines add to the subtotal
        nets[-1] = money(nets[-1] + abs(subtotal) - sum(nets, Decimal("0")))
        how = "the lines add to the printed subtotal plus VAT"
    for ln, net in zip(lines, nets):
        sign = Decimal("-1") if (_dec(ln.get("amount")) or 0) < 0 else Decimal("1")
        ln["amount"] = str(money(net * sign))
    return f"The line amounts were read from a column that includes VAT ({how}); the net amounts are used."


def check_amounts(extraction: dict, model_working: dict | None, tolerance: Decimal, vat_rate: Decimal) -> tuple[list[Flag], dict]:
    """Recompute lines → subtotal, VAT and total, compare with what is printed and with the model's own
    working. Returns (flags, checks) where checks holds every number and its working."""
    flags: list[Flag] = []
    a = extraction.get("amounts") or {}
    subtotal, vat, total = (_dec(a.get(k)) for k in ("subtotal", "vat", "total"))
    lines = extraction.get("lines") or []
    checks: dict = {"printed": {"subtotal": a.get("subtotal"), "vat": a.get("vat"), "total": a.get("total")},
                    "tolerance": str(tolerance)}
    note = lines_to_net(extraction, tolerance, vat_rate)
    if note:
        checks["line_amounts"] = note

    line_sum = sum((abs(_dec(ln.get("amount")) or Decimal("0")) for ln in lines), Decimal("0"))
    def rate(ln):  # a line whose rate is not printed is taken at the standard rate; 0.00 stays 0 (exempt)
        r = _dec(ln.get("vat_rate"))
        return vat_rate if r is None else r

    line_vat = sum((money(abs(_dec(ln.get("amount")) or 0) * rate(ln)) for ln in lines), Decimal("0"))
    # VAT may be rounded per line or once on the whole invoice; both are accepted.
    whole_vat = money(sum(((abs(_dec(ln.get("amount")) or 0)) * rate(ln) for ln in lines), Decimal("0")))
    if lines and subtotal is not None:
        diff = abs(line_sum - abs(subtotal))
        checks["lines_vs_subtotal"] = {"working": f"sum of {len(lines)} line amounts = {money(line_sum)}; "
                                                  f"printed subtotal {money(abs(subtotal))}",
                                       "difference": str(money(diff)), "ok": diff <= tolerance}
        if diff > tolerance:
            flags.append(Flag("TOTAL_MISMATCH", f"Lines add to {money(line_sum)} but the printed subtotal is "
                                                f"{money(abs(subtotal))} (difference {money(diff)}).", checks["lines_vs_subtotal"]))
    if subtotal is not None and vat is not None and total is not None:
        expected_total = abs(subtotal) + abs(vat)
        diff = abs(expected_total - abs(total))
        checks["subtotal_plus_vat"] = {"working": f"{money(abs(subtotal))} + VAT {money(abs(vat))} = {money(expected_total)}; "
                                                  f"printed total {money(abs(total))}",
                                       "difference": str(money(diff)), "ok": diff <= tolerance}
        if diff > tolerance and not any(f.code == "TOTAL_MISMATCH" for f in flags):
            flags.append(Flag("TOTAL_MISMATCH", f"Subtotal {money(abs(subtotal))} + VAT {money(abs(vat))} = "
                                                f"{money(expected_total)} but the printed total is {money(abs(total))}.",
                              checks["subtotal_plus_vat"]))
    if vat is not None and subtotal is not None:
        expected_vat = line_vat if lines else money(abs(subtotal) * vat_rate)
        basis = "sum of each line amount × its VAT rate" if lines else f"subtotal × {vat_rate}"
        diff = abs(expected_vat - abs(vat))
        if lines and abs(whole_vat - abs(vat)) < diff:
            expected_vat, diff = whole_vat, abs(whole_vat - abs(vat))
            basis = "VAT on all lines, rounded once"
        checks["vat"] = {"working": f"{basis} = {money(expected_vat)}; printed VAT {money(abs(vat))}",
                         "difference": str(money(diff)), "ok": diff <= tolerance}
        if diff > tolerance:
            flags.append(Flag("VAT_MISMATCH", f"VAT should be {money(expected_vat)} ({basis}) but the document shows "
                                              f"{money(abs(vat))}.", checks["vat"]))
    # The model's own working must agree with the validator (independent recomputation).
    if model_working and not note:   # after a column correction the model's own working used the wrong column
        disagreements = {}
        for key, ours in (("computed_subtotal", money(line_sum) if lines else None),
                          ("computed_vat", (whole_vat if abs((_dec(model_working.get("computed_vat")) or 0) - whole_vat)
                                            < abs((_dec(model_working.get("computed_vat")) or 0) - line_vat) else line_vat)
                           if lines else None),
                          ("computed_total", money((money(line_sum) if lines else abs(subtotal or 0)) +
                                                   (money(line_vat) if lines else abs(vat or 0))))):
            theirs = _dec(model_working.get(key))
            if ours is None or theirs is None:
                continue
            if abs(abs(theirs) - ours) > tolerance:
                disagreements[key] = {"model": str(money(abs(theirs))), "validator": str(ours)}
        checks["model_vs_validator"] = {"disagreements": disagreements, "ok": not disagreements,
                                        "model_working": model_working.get("steps")}
        if disagreements:
            flags.append(Flag("VALIDATOR_DISAGREES", "The model's calculation differs from the validator's: " +
                              "; ".join(f"{k} {v['model']} vs {v['validator']}" for k, v in disagreements.items()),
                              {"disagreements": disagreements}))
    return flags, checks


def check_fields(extraction: dict, category: str, confidences: dict, threshold: Decimal, today: date,
                 stale_days: int) -> list[Flag]:
    flags: list[Flag] = []
    missing = [p for p in REQUIRED.get(category, ()) if get(extraction, p) in (None, "")]
    if missing:
        flags.append(Flag("MISSING_REQUIRED_FIELD", "Not found on the document: " + ", ".join(missing),
                          {"fields": missing}))
    d = get(extraction, "document.date")
    if d:
        try:
            dd = date.fromisoformat(str(d))
            if dd > today:
                flags.append(Flag("FUTURE_OR_STALE_DATE", f"The document date {dd} is in the future.", {"date": str(dd)}))
            elif dd < today - timedelta(days=stale_days):
                flags.append(Flag("FUTURE_OR_STALE_DATE", f"The document date {dd} is more than {stale_days} days old.",
                                  {"date": str(dd)}))
        except ValueError:
            flags.append(Flag("MISSING_REQUIRED_FIELD", f"The date {d!r} could not be read.", {"fields": ["document.date"]}))
    cur = get(extraction, "document.currency")
    if cur and cur != "AED":
        flags.append(Flag("NON_AED_CURRENCY", f"The document is in {cur}; only AED is paid automatically.",
                          {"currency": cur}))
    # A field the document does not print (e.g. subtotal and VAT on a statement of account) has nothing to be
    # unsure about: its confidence is ignored. A required field that is missing is flagged above instead.
    low = {k: float(v) for k, v in confidences.items()
           if v is not None and Decimal(str(v)) <= threshold and get(extraction, k) not in (None, "")}
    if low:
        flags.append(Flag("LOW_CONFIDENCE_FIELD", "Not sure enough about: " +
                          ", ".join(f"{k} ({v:.2f})" for k, v in sorted(low.items())), {"fields": low}))
    return flags


def min_confidence(confidences: dict) -> Decimal | None:
    vals = [Decimal(str(v)) for v in confidences.values() if v is not None]
    return min(vals) if vals else None
