"""Files kept in two places must stay identical (the copies exist so each service image is self-contained)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "common"))
sys.path.insert(0, str(ROOT / "tools"))

COPIES = [
    ("data/master/status_machines.json", "services/common/uc3common/books/status_machines.json"),
    ("data/master/flags.json", "services/common/uc3common/books/flags.json"),
    ("schemas/extraction.schema.json", "services/worker/uc3jobs/invoice/extraction.schema.json"),
]


def test_copies_are_identical():
    for a, b in COPIES:
        assert (ROOT / a).read_bytes() == (ROOT / b).read_bytes(), f"{b} differs from {a}: copy it again"


def test_bank_file_writer_matches_the_reference_validator():
    """uc3common.bankfile (in the images) and tools/bank_file.py (the reference) accept the same files."""
    import bank_file as reference
    from uc3common import bankfile

    def iban(bban):
        n = int("".join(str(int(c, 36)) for c in bban + "AE00"))
        return f"AE{98 - n % 97:02d}{bban}"

    pays = [{"name": "Fresh Farms Trading", "iban": iban("0331234567890123456"), "bic": "BOMLAEAD",
             "amount": "1050.00", "reference": "INV FF-1"},
            {"name": "Al Fajr Bread Factory", "iban": iban("0261234567890123456"), "bic": "EBILAEAD",
             "amount": "664.86", "reference": "AFB750"}]
    text, digest = bankfile.write("B-2026-W52", 1, iban("0260001015555555501"), "2026-12-21", pays)
    assert bankfile.validate(text) == [] and reference.validate(text) == []
    assert bankfile.trailer_hash(text) == digest == bankfile.content_hash(text)
    bad = text.replace("1050.00", "1050.10")
    assert bankfile.validate(bad) and reference.validate(bad)
