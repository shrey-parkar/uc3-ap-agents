"""Bank bulk-upload file format (our own design, "UC3-BULK v1") and its validator.

This is validation code (allowed by ground rule 2): it never decides what to pay,
it only checks that a file the Payment Agent produced is well-formed and that
its header totals agree with its lines.

Format (UTF-8, comma-separated, no quotes needed because names are cleaned):
  H,<format>,<batch_code>,<version>,<debit_iban>,<value_date YYYY-MM-DD>,<line_count>,<total_amount>
  P,<seq>,<beneficiary_name>,<iban>,<bic>,<amount>,<currency>,<payment_reference>
  ...
  T,<line_count>,<total_amount>,<sha256 of all H and P lines joined by \n>
"""
from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

FORMAT = "UC3-BULK-1"
AMOUNT_RE = re.compile(r"^[0-9]{1,13}\.[0-9]{2}$")
NAME_RE = re.compile(r"^[A-Za-z0-9 .&\-/]{1,70}$")
REF_RE = re.compile(r"^[A-Za-z0-9 \-/]{1,140}$")
BIC_RE = re.compile(r"^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def iban_is_valid(iban: str) -> bool:
    """ISO 13616 mod-97 check. UAE IBANs are 23 characters."""
    iban = iban.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{10,30}", iban):
        return False
    if iban.startswith("AE") and len(iban) != 23:
        return False
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(numeric) % 97 == 1


@dataclass
class Problem:
    line: int
    message: str


def validate(text: str, allowed_ibans: set[str] | None = None) -> list[Problem]:
    """Return a list of problems; empty list means the file is valid.

    allowed_ibans: if given, every beneficiary IBAN must be in this set
    (the creditor master's current accounts).
    """
    problems: list[Problem] = []
    lines = [ln for ln in text.replace("\r\n", "\n").split("\n") if ln != ""]
    if len(lines) < 3:
        return [Problem(0, "file must have a header, at least one payment line and a trailer")]

    header = lines[0].split(",")
    if len(header) != 8 or header[0] != "H":
        return [Problem(1, "first line must be a header with 8 fields")]
    _, fmt, _batch, version, debit_iban, value_date, h_count, h_total = header
    if fmt != FORMAT:
        problems.append(Problem(1, f"format must be {FORMAT}"))
    if not re.fullmatch(r"v[0-9]+", version):
        problems.append(Problem(1, "version must look like v1"))
    if not iban_is_valid(debit_iban):
        problems.append(Problem(1, "debit IBAN is not valid"))
    if not DATE_RE.fullmatch(value_date):
        problems.append(Problem(1, "value date must be YYYY-MM-DD"))
    if not AMOUNT_RE.fullmatch(h_total):
        problems.append(Problem(1, "header total must have exactly 2 decimals"))

    total = Decimal("0.00")
    seqs: list[int] = []
    seen_refs: set[str] = set()
    payment_lines = lines[1:-1]
    for idx, raw in enumerate(payment_lines, start=2):
        f = raw.split(",")
        if len(f) != 8 or f[0] != "P":
            problems.append(Problem(idx, "payment line must start with P and have 8 fields"))
            continue
        _, seq, name, iban, bic, amount, currency, ref = f
        try:
            seqs.append(int(seq))
        except ValueError:
            problems.append(Problem(idx, "sequence must be a number"))
        if not NAME_RE.fullmatch(name):
            problems.append(Problem(idx, "beneficiary name has characters the bank will not accept"))
        if not iban_is_valid(iban):
            problems.append(Problem(idx, f"IBAN {iban} fails the checksum"))
        if allowed_ibans is not None and iban not in allowed_ibans:
            problems.append(Problem(idx, f"IBAN {iban} is not a current creditor account"))
        if not BIC_RE.fullmatch(bic):
            problems.append(Problem(idx, "BIC is not valid"))
        if currency != "AED":
            problems.append(Problem(idx, "currency must be AED"))
        if not REF_RE.fullmatch(ref):
            problems.append(Problem(idx, "payment reference has invalid characters"))
        if ref in seen_refs:
            problems.append(Problem(idx, "payment reference repeated (possible double payment)"))
        seen_refs.add(ref)
        if not AMOUNT_RE.fullmatch(amount):
            problems.append(Problem(idx, "amount must be positive with exactly 2 decimals"))
            continue
        try:
            value = Decimal(amount)
        except InvalidOperation:
            problems.append(Problem(idx, "amount is not a number"))
            continue
        if value <= 0:
            problems.append(Problem(idx, "amount must be greater than zero"))
        total += value

    if seqs and seqs != list(range(1, len(seqs) + 1)):
        problems.append(Problem(0, "sequence numbers must run 1, 2, 3 ... without gaps"))

    trailer = lines[-1].split(",")
    t_line = len(lines)
    if len(trailer) != 4 or trailer[0] != "T":
        problems.append(Problem(t_line, "last line must be a trailer with 4 fields"))
        return problems
    _, t_count, t_total, t_hash = trailer

    n = len(payment_lines)
    if h_count != str(n) or t_count != str(n):
        problems.append(Problem(t_line, f"line count mismatch: header {h_count}, trailer {t_count}, actual {n}"))
    if AMOUNT_RE.fullmatch(h_total) and Decimal(h_total) != total:
        problems.append(Problem(1, f"header total {h_total} != sum of lines {total:.2f}"))
    if t_total != h_total:
        problems.append(Problem(t_line, "trailer total differs from header total"))
    expected_hash = hashlib.sha256("\n".join(lines[:-1]).encode("utf-8")).hexdigest()
    if t_hash != expected_hash:
        problems.append(Problem(t_line, "trailer hash does not match the file content (file was changed)"))
    return problems


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python tools/bank_file.py <file.csv>")
        return 2
    problems = validate(Path(argv[1]).read_text(encoding="utf-8"))
    for p in problems:
        print(f"line {p.line}: {p.message}")
    print("VALID" if not problems else f"INVALID ({len(problems)} problems)")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
