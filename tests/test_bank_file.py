"""The bank file validator must accept a good file and catch every kind of tampering."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from bank_file import validate  # noqa: E402

SAMPLE = (ROOT / "data" / "samples" / "bank_file_example.csv").read_text(encoding="utf-8")
SUPPLIERS = json.loads((ROOT / "data" / "master" / "suppliers.json").read_text(encoding="utf-8"))
CURRENT_IBANS = {s["bank"]["iban"] for s in SUPPLIERS}


def messages(text, **kw):
    return [p.message for p in validate(text, **kw)]


def test_sample_is_valid_against_creditor_master():
    assert messages(SAMPLE, allowed_ibans=CURRENT_IBANS) == []


def test_changed_amount_is_caught():
    tampered = SAMPLE.replace(",4870.00,", ",4970.00,")
    msgs = messages(tampered)
    assert any("header total" in m for m in msgs)
    assert any("hash" in m for m in msgs)


def test_swapped_iban_is_caught():
    lines = SAMPLE.splitlines()
    fields = lines[1].split(",")
    fields[3] = "AE070331234567890123456"   # valid-looking, not a creditor account
    lines[1] = ",".join(fields)
    msgs = messages("\n".join(lines), allowed_ibans=CURRENT_IBANS)
    assert any("not a current creditor account" in m or "checksum" in m for m in msgs)


def test_repeated_reference_is_caught():
    lines = SAMPLE.splitlines()
    dup = lines[1].split(",")
    dup[1] = "4"
    lines.insert(-1, ",".join(dup))
    assert any("repeated" in m for m in messages("\n".join(lines)))


def test_negative_or_badly_formatted_amount_is_caught():
    assert any("amount" in m for m in messages(SAMPLE.replace(",3307.80,", ",-3307.80,")))
    assert any("amount" in m for m in messages(SAMPLE.replace(",3307.80,", ",3307.8,")))


def test_missing_trailer_is_caught():
    assert messages("\n".join(SAMPLE.splitlines()[:-1]))
