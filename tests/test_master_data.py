"""Master data must be internally consistent and realistic enough to test the agents."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from bank_file import iban_is_valid  # noqa: E402

MASTER = ROOT / "data" / "master"
ARABIC_RE = re.compile(r"^[؀-ۿ\s.\-–]+$")


def load(name):
    return json.loads((MASTER / name).read_text(encoding="utf-8"))


def test_counts_match_the_brief():
    assert len(load("outlets.json")) == 6
    assert len(load("suppliers.json")) == 25


def test_ids_are_unique():
    suppliers = load("suppliers.json")
    assert len({s["creditor_id"] for s in suppliers}) == 25
    assert len({o["outlet_id"] for o in load("outlets.json")}) == 6
    assert len({o["code"] for o in load("outlets.json")}) == 6


def test_trns_are_15_digits_and_unique_across_everyone():
    trns = [s["trn"] for s in load("suppliers.json")] + [load("company.json")["trn"]]
    trns += [u["trn"] for u in load("unknown_suppliers.json")]
    trns += [m["trn"] for m in load("petty_cash_merchants.json") if m["trn"]]
    assert all(re.fullmatch(r"[0-9]{15}", t) for t in trns)
    assert len(trns) == len(set(trns))


def test_ibans_pass_checksum_and_are_unique():
    ibans = [s["bank"]["iban"] for s in load("suppliers.json")] + [load("company.json")["iban"]]
    assert all(iban_is_valid(i) for i in ibans)
    assert all(len(i) == 23 and i.startswith("AE") for i in ibans)
    assert len(ibans) == len(set(ibans))


def test_iban_checker_rejects_a_changed_digit():
    good = load("suppliers.json")[0]["bank"]["iban"]
    bad = good[:-1] + ("0" if good[-1] != "0" else "1")
    assert not iban_is_valid(bad)


def test_arabic_names_contain_only_arabic():
    for s in load("suppliers.json"):
        assert ARABIC_RE.fullmatch(s["name_ar"]), s["name_ar"]
    for o in load("outlets.json"):
        assert ARABIC_RE.fullmatch(o["name_ar"]), o["name_ar"]


def test_aliases_never_point_to_two_suppliers():
    owner = {}
    for s in load("suppliers.json"):
        for name in [s["name_en"], s["name_ar"], *s["aliases"]]:
            key = name.casefold()
            assert key not in owner or owner[key] == s["creditor_id"], f"{name} used by {owner.get(key)} and {s['creditor_id']}"
            owner[key] = s["creditor_id"]


def test_unknown_supplier_is_really_unknown():
    known = set()
    for s in load("suppliers.json"):
        known |= {n.casefold() for n in [s["name_en"], s["name_ar"], *s["aliases"]]}
    for u in load("unknown_suppliers.json"):
        assert u["name_en"].casefold() not in known


def test_every_bilingual_supplier_has_an_arabic_alias():
    for s in load("suppliers.json"):
        if s["bilingual"]:
            assert any(ARABIC_RE.fullmatch(a) for a in s["aliases"]), s["creditor_id"]


def test_flag_codes_unique_and_actions_defined():
    flags = load("flags.json")
    codes = [f["code"] for f in flags["flags"]]
    assert len(codes) == len(set(codes))
    for f in flags["flags"]:
        assert f["severity"] in flags["severity_levels"]
        assert set(f["actions"]) <= set(flags["resolution_actions"]), f["code"]


def test_aliases_unique_ignoring_case():
    """Azure SQL compares text case-insensitively (CI collation), so 'PackRight' and 'Packright'
    would break UQ_creditor_aliases_alias. Found on the first real migration."""
    import json
    from collections import defaultdict
    from pathlib import Path
    suppliers = json.loads((Path(__file__).resolve().parents[1] / "data/master/suppliers.json").read_text(encoding="utf-8"))
    seen = defaultdict(list)
    for s in suppliers:
        for a in s["aliases"]:
            seen[a.strip().casefold()].append(s["creditor_id"])
    clashes = {k: v for k, v in seen.items() if len(v) > 1}
    assert not clashes, clashes
