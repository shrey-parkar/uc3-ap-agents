"""Generate data/master/{company,outlets,suppliers,...}.json from master_data_source.py.

Deterministic: the same seed always gives the same TRNs and IBANs.
Usage:  python tools/generate_master_data.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import master_data_source as src  # noqa: E402

SEED = 20261213
OUT = ROOT / "data" / "master"


def iban_check_digits(country: str, bban: str) -> str:
    """ISO 13616 check digits: move country+'00' to the end, letters->numbers, 98 - mod 97."""
    rearranged = bban + country + "00"
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return f"{98 - int(numeric) % 97:02d}"


def make_ae_iban(rng: random.Random, bank_code: str) -> str:
    account = "".join(rng.choice("0123456789") for _ in range(16))
    bban = bank_code + account
    return "AE" + iban_check_digits("AE", bban) + bban


def make_trn(rng: random.Random, used: set[str]) -> str:
    while True:
        trn = "100" + "".join(rng.choice("0123456789") for _ in range(11)) + "3"
        if trn not in used:
            used.add(trn)
            return trn


def main() -> None:
    rng = random.Random(SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    banks = {b["bank_code"]: b for b in src.BANKS}
    used_trns: set[str] = set()

    company = dict(src.COMPANY)
    company["trn"] = make_trn(rng, used_trns)
    company["iban"] = make_ae_iban(rng, company["bank_code"])

    suppliers = []
    for i, s in enumerate(src.SUPPLIERS, start=1):
        bank = banks[s["bank"]]
        suppliers.append({
            "creditor_id": f"CR-{i:03d}",
            "name_en": s["name_en"],
            "name_ar": s["name_ar"],
            "aliases": s["aliases"],
            "category": s["category"],
            "trn": make_trn(rng, used_trns),
            "terms_text": s["terms_text"],
            "terms_ref": s["terms_ref"],
            "invoice_prefix": s["invoice_prefix"],
            "bilingual": s["bilingual"],
            "bank": {
                "bank_name": bank["bank_name"],
                "bic": bank["bic"],
                "iban": make_ae_iban(rng, bank["bank_code"]),
                "account_name": s["name_en"],
                "verified_on": "2026-01-15",
            },
            "currency": "AED",
            "active": True,
        })

    unknown = []
    for s in src.UNKNOWN_SUPPLIERS:
        unknown.append({**s, "trn": make_trn(rng, used_trns),
                        "iban": make_ae_iban(rng, rng.choice(list(banks)))})

    merchants = []
    for i, m in enumerate(src.PETTY_CASH_MERCHANTS, start=1):
        merchants.append({"merchant_id": f"PCM-{i:03d}", **m,
                          "trn": make_trn(rng, used_trns) if m["has_trn"] else None})

    files = {
        "company.json": company,
        "outlets.json": src.OUTLETS,
        "banks.json": src.BANKS,
        "suppliers.json": suppliers,
        "unknown_suppliers.json": unknown,
        "petty_cash_merchants.json": merchants,
    }
    for name, payload in files.items():
        (OUT / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote data/master/{name}")


if __name__ == "__main__":
    main()
