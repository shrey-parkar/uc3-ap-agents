"""Check the payment-terms catalogue's worked examples.

The small date functions below exist ONLY in tests, to prove the ground-truth
examples are right. Agent code must never compute due dates with rules like
these (ground rule 2): the Payment Agent's LLM reads the terms text and uses the
generic add_days / end_of_month tools.
"""
import calendar
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOGUE = json.loads((ROOT / "data" / "master" / "payment_terms.json").read_text(encoding="utf-8"))
SUPPLIERS = json.loads((ROOT / "data" / "master" / "suppliers.json").read_text(encoding="utf-8"))
TERMS = {t["ref"]: t for t in CATALOGUE["terms"]}


def d(s):
    return date.fromisoformat(s)


def eom(x):
    return x.replace(day=calendar.monthrange(x.year, x.month)[1])


def next_month_first(x):
    return (eom(x) + timedelta(days=1))


EXPECTED = {
    "NET_7": lambda e: e["invoice_date"] + timedelta(days=7),
    "NET_15": lambda e: e["invoice_date"] + timedelta(days=15),
    "NET_30": lambda e: e["invoice_date"] + timedelta(days=30),
    "NET_45": lambda e: e["invoice_date"] + timedelta(days=45),
    "NET_60": lambda e: e["invoice_date"] + timedelta(days=60),
    "EOM_PLUS_30": lambda e: eom(e["invoice_date"]) + timedelta(days=30),
    "EOM_PLUS_45": lambda e: eom(e["invoice_date"]) + timedelta(days=45),
    "NET_30_THEN_EOM": lambda e: eom(e["invoice_date"] + timedelta(days=30)),
    "END_OF_NEXT_MONTH": lambda e: eom(next_month_first(e["invoice_date"])),
    "COD": lambda e: e["received_date"],
    "IMMEDIATE": lambda e: e["invoice_date"],
}


def _example(ref):
    return {k: (d(v) if isinstance(v, str) and len(v) == 10 and v[4] == "-" else v)
            for k, v in TERMS[ref]["example"].items()}


def test_single_due_examples_are_correct():
    for ref, rule in EXPECTED.items():
        ex = _example(ref)
        assert rule(ex) == ex["due"], ref


def test_advance_examples_are_correct():
    ex = _example("ADVANCE_50_BALANCE_30")
    assert [d(x) for x in ex["due"]] == [ex["advance_invoice_date"], ex["completion_date"] + timedelta(days=30)]
    ex = _example("ADVANCE_50_BALANCE_ON_DELIVERY")
    assert [d(x) for x in ex["due"]] == [ex["advance_invoice_date"], ex["received_date"]]


def test_ambiguous_readings_really_differ():
    ex = _example("AMBIGUOUS_30_EOM")
    reading_a = EXPECTED["EOM_PLUS_30"](ex)
    reading_b = EXPECTED["NET_30_THEN_EOM"](ex)
    assert reading_a == ex["reading_a_due"] and reading_b == ex["reading_b_due"]
    assert reading_a != reading_b


def test_ambiguous_readings_can_coincide():
    ex = {"invoice_date": date(2027, 3, 15)}
    assert EXPECTED["EOM_PLUS_30"](ex) == EXPECTED["NET_30_THEN_EOM"](ex) == date(2027, 4, 30)


def test_month_end_edge_cases():
    # 31 Jan + 30 days lands in March; end of February in a leap year
    assert EXPECTED["NET_30_THEN_EOM"]({"invoice_date": date(2027, 1, 31)}) == date(2027, 3, 31)
    assert EXPECTED["EOM_PLUS_30"]({"invoice_date": date(2028, 2, 10)}) == date(2028, 3, 30)
    assert EXPECTED["END_OF_NEXT_MONTH"]({"invoice_date": date(2026, 12, 31)}) == date(2027, 1, 31)


def test_every_supplier_terms_text_is_in_the_catalogue():
    for s in SUPPLIERS:
        term = TERMS[s["terms_ref"]]
        assert s["terms_text"] in term["phrases"], f"{s['creditor_id']}: {s['terms_text']}"


def test_seed_data_exercises_every_kind_of_term():
    used = {s["terms_ref"] for s in SUPPLIERS}
    for must in ["NET_30", "EOM_PLUS_30", "NET_30_THEN_EOM", "COD", "ADVANCE_50_BALANCE_30", "AMBIGUOUS_30_EOM"]:
        assert must in used
