"""Phase 2: the generated document set must meet the brief and be internally consistent.

The generator runs into a temporary folder (about 6 seconds), so these tests check the code,
not a stale copy of its output.
"""
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import cv2
import jsonschema
import numpy as np
import pikepdf
import pymupdf
import pytest
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ["cross_outlet_duplicate", "rescanned_duplicate", "total_mismatch", "supplier_name_variant",
            "unknown_supplier", "unapplied_credit_note", "received_not_invoiced"]


def build(out: Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "tools" / "gen" / "build.py"), "--out", str(out),
                    "--sql-out", str(out / "S002__history.sql")], check=True, capture_output=True)


@pytest.fixture(scope="module")
def gen(tmp_path_factory):
    out = tmp_path_factory.mktemp("generated")
    build(out)
    manifest = list(csv.DictReader((out / "manifest.csv").open(encoding="utf-8")))
    labels = {}
    for lp in (out / "labels").rglob("*.json"):
        lab = json.loads(lp.read_text(encoding="utf-8"))
        labels[lab["file_name"]] = lab
    problems = list(csv.DictReader((out / "problems.csv").open(encoding="utf-8")))
    seed = {n: json.loads((out / "mock_seed" / f"{n}.json").read_text(encoding="utf-8"))
            for n in ("history_invoices", "history_payments", "goods_received")}
    return {"out": out, "manifest": manifest, "labels": labels, "problems": problems, "seed": seed}


def path(gen, rel):
    return gen["out"] / "uploads" / rel


def segs(gen):
    for lab in gen["labels"].values():
        for s in lab["segments"]:
            yield lab, s


def money(x):
    return Decimal(x)


# ------------------------------------------------------------------ brief requirements
def test_volume_layouts_and_outlets(gen):
    m = gen["manifest"]
    assert 250 <= len(m) <= 300
    layouts = {r["layout"] for r in m if r["layout"]}
    invoice_like = {l for l in layouts if l not in ("L09_sales_report",)}
    assert len(invoice_like) >= 8
    assert {r["outlet"] for r in m} == {f"outlet-0{i}" for i in range(1, 7)}
    assert {p.name for p in (gen["out"] / "uploads").iterdir()} == {f"outlet-0{i}" for i in range(1, 7)}


def test_bilingual_scanned_and_photographed_documents_exist(gen):
    visuals = Counter(r["visual"] for r in gen["manifest"])
    assert visuals["scanned"] >= 20 and visuals["phone_photo"] >= 20
    arabic = 0
    for r in gen["manifest"]:
        if r["render"] == "pdf" and r["layout"] in ("L01_bilingual_classic", "L04_arabic_first"):
            text = pymupdf.open(path(gen, r["file"]))[0].get_text()
            arabic += any("؀" <= ch <= "ۿ" or "ﭐ" <= ch <= "﻿" for ch in text)
    assert arabic >= 30


def test_every_required_problem_is_in_both_splits(gen):
    by = defaultdict(set)
    for p in gen["problems"]:
        by[p["problem"]].add(p["split"])
    for prob in REQUIRED:
        assert by[prob] == {"build", "test"}, prob


def test_split_is_about_80_20_and_duplicates_stay_together(gen):
    m = gen["manifest"]
    share = sum(r["split"] == "test" for r in m) / len(m)
    assert 0.17 <= share <= 0.23
    for lab, s in segs(gen):
        if s.get("duplicate_of"):
            src = gen["labels"][s["duplicate_of"]["file_name"]]
            assert src["split"] == lab["split"], lab["file_name"]


# ------------------------------------------------------------------ labels
def _validator():
    reg = Registry()
    for name in ("extraction.schema.json", "label.schema.json"):
        sch = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
        reg = reg.with_resource(sch["$id"], Resource.from_contents(sch))
    sch = json.loads((ROOT / "schemas" / "label.schema.json").read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(sch, registry=reg, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)


def test_every_file_has_a_valid_label_with_the_right_hash(gen):
    v = _validator()
    assert len(gen["labels"]) == len(gen["manifest"])
    for rel, lab in gen["labels"].items():
        v.validate(lab)
        assert hashlib.sha256(path(gen, rel).read_bytes()).hexdigest() == lab["sha256"], rel


def test_flags_in_labels_exist_in_catalogue(gen):
    codes = {f["code"] for f in json.loads((ROOT / "data/master/flags.json").read_text(encoding="utf-8"))["flags"]}
    for _, s in segs(gen):
        assert set(s["expected_flags"]) <= codes


def test_duplicate_of_points_at_a_real_segment(gen):
    for lab, s in segs(gen):
        d = s.get("duplicate_of")
        if d:
            src = gen["labels"][d["file_name"]]
            assert 1 <= d["segment_no"] <= len(src["segments"])
            assert s["expected_status"] == "duplicate_blocked"


# ------------------------------------------------------------------ arithmetic
def test_amounts_add_up_except_where_planted(gen):
    q = Decimal("0.01")
    checked = 0
    for lab, s in segs(gen):
        f = s.get("fields")
        if not f or f["category"] == "supplier_statement":
            continue
        lines = f["lines"]
        for l in lines:
            assert (Decimal(l["quantity"]) * Decimal(l["unit_price"])).quantize(q, ROUND_HALF_UP) == money(l["amount"])
        sub = sum(money(l["amount"]) for l in lines)
        assert sub == money(f["amounts"]["subtotal"])
        taxable = sum(money(l["amount"]) for l in lines if Decimal(l["vat_rate"]) > 0)
        vat_ok = (taxable * Decimal("0.05")).quantize(q, ROUND_HALF_UP) == money(f["amounts"]["vat"])
        total_ok = sub + money(f["amounts"]["vat"]) == money(f["amounts"]["total"])
        planted = set(lab["seeded_problems"])
        if s["expected_flags"] == ["TOTAL_MISMATCH"]:
            assert not total_ok, lab["file_name"]
        elif s["expected_flags"] == ["VAT_MISMATCH"]:
            assert not vat_ok and total_ok, lab["file_name"]
        else:
            assert vat_ok and total_ok, lab["file_name"]
        if f["category"] in ("credit_note", "petty_cash_credit"):
            assert money(f["amounts"]["total"]) < 0
        checked += 1
    assert checked > 200


def test_statement_balances_run_correctly(gen):
    n = 0
    for lab, s in segs(gen):
        f = s.get("fields")
        if f and f["category"] == "supplier_statement":
            bal = money(f["amounts"]["opening_balance"])
            for r in f["statement_lines"]:
                bal = bal + money(r["debit"]) - money(r["credit"])
                assert bal == money(r["running_balance"])
            assert bal == money(f["amounts"]["closing_balance"])
            n += 1
    assert n == 12


# ------------------------------------------------------------------ file formats
def test_digital_pdfs_carry_their_invoice_number_and_scans_carry_no_text(gen):
    for r in gen["manifest"]:
        lab = gen["labels"][r["file"]]
        if r["render"] == "pdf" and lab["segments"] and lab["segments"][0]["category"] == "supplier_invoice":
            text = "".join(p.get_text() for p in pymupdf.open(path(gen, r["file"])))
            assert lab["segments"][0]["fields"]["document"]["number"] in text, r["file"]
        if r["render"] == "scan_pdf":
            assert all(not p.get_text().strip() for p in pymupdf.open(path(gen, r["file"]))), r["file"]


def test_photos_open_and_are_wide_enough_for_the_gate(gen):
    for r in gen["manifest"]:
        if r["render"] in ("photo_jpg", "photo_blur_jpg", "tiff"):
            img = cv2.imread(str(path(gen, r["file"])))
            assert img is not None and img.shape[1] >= 600, r["file"]


def test_heic_is_a_real_heic(gen):
    import pillow_heif
    heics = [r for r in gen["manifest"] if r["render"] == "heic"]
    assert len(heics) == 1
    pillow_heif.open_heif(path(gen, heics[0]["file"]))


def test_bad_files_are_bad_in_the_way_their_label_says(gen):
    by_reason = {r["intake_reason"]: r for r in gen["manifest"] if r["intake"] in ("rejected", "ignored")}
    p = lambda reason: path(gen, by_reason[reason]["file"])
    assert p("empty_or_too_small").stat().st_size == 0
    assert p("too_large").stat().st_size > 10 * 1024 * 1024
    assert pymupdf.open(p("password_protected")).needs_pass
    with pytest.raises(Exception):
        pymupdf.open(p("damaged"))[0].get_text()
    assert p("type_mismatch").read_bytes()[:2] == b"MZ"
    blank = pymupdf.open(p("blank"))
    assert len(blank) == 1 and not blank[0].get_text().strip()
    assert len(pymupdf.open(p("page_count"))) > 30
    assert cv2.imread(str(p("resolution"))).shape[1] < 500
    with pikepdf.open(p("active_content")) as pdf:
        assert pdf.Root.OpenAction.S == pikepdf.Name.JavaScript
    assert p("unsupported_type").suffix == ".docx"
    junk = [r for r in gen["manifest"] if r["intake_reason"] == "junk"]
    assert {Path(r["file"]).name for r in junk} == {"Thumbs.db", ".DS_Store"}


def test_identical_copies_really_are_identical(gen):
    copies = [r for r in gen["manifest"] if r["render"] == "copy"]
    assert len(copies) == 3
    for r in copies:
        lab = gen["labels"][r["file"]]
        src = lab["notes"].replace("identical bytes to ", "")
        assert path(gen, r["file"]).read_bytes() == path(gen, src).read_bytes()


# ------------------------------------------------------------------ the three views agree except where planted
def test_every_delivered_invoice_has_a_goods_received_record(gen):
    grns = {(g["creditor_id"], g["outlet_id"], g["received_date"]) for g in gen["seed"]["goods_received"]}
    suppliers = {s["creditor_id"]: s for s in json.loads((ROOT / "data/master/suppliers.json").read_text(encoding="utf-8"))}
    for lab, s in segs(gen):
        if s["category"] != "supplier_invoice" or not s["creditor_id"] or s.get("duplicate_of"):
            continue
        if suppliers[s["creditor_id"]]["category"] in ("maintenance", "uniforms"):
            continue   # delivery/completion comes days after the invoice
        if "wrong_outlet" in lab["seeded_problems"]:
            continue   # GRN belongs to the uploading outlet, the printed address is wrong
        key = (s["creditor_id"], lab["outlet_id"], s["fields"]["document"]["date"])
        if "invoiced_not_received" in lab["seeded_problems"]:
            assert key not in grns, lab["file_name"]
        else:
            assert key in grns, lab["file_name"]


def test_statement_problems_are_visible_in_the_data(gen):
    stmt_refs = {}
    for lab, s in segs(gen):
        f = s.get("fields")
        if f and f["category"] == "supplier_statement":
            for r in f["statement_lines"]:
                stmt_refs[r["reference"]] = money(r["debit"]) - money(r["credit"])
    labelled_numbers = {s["fields"]["document"]["number"]: money(s["fields"]["amounts"]["total"])
                        for _, s in segs(gen) if s.get("fields") and s["fields"]["document"]["number"]}
    history_numbers = {h["invoice_no"] for h in gen["seed"]["history_invoices"]}
    for p in gen["problems"]:
        if p["problem"] == "missing_invoice":
            assert p["reference"] in stmt_refs
            assert p["reference"] not in labelled_numbers and p["reference"] not in history_numbers
        if p["problem"] == "price_difference":
            assert stmt_refs[p["reference"]] != labelled_numbers[p["reference"]]
        if p["problem"] == "unapplied_credit_note":
            assert stmt_refs[p["reference"]] < 0
        if p["problem"] == "received_not_invoiced":
            assert any(g["grn_no"] == p["reference"] and g["supplier_invoice_ref"] is None for g in gen["seed"]["goods_received"])


def test_due_dates_present_except_for_ambiguous_terms(gen):
    suppliers = {s["creditor_id"]: s for s in json.loads((ROOT / "data/master/suppliers.json").read_text(encoding="utf-8"))}
    for lab, s in segs(gen):
        if s["category"] != "supplier_invoice" or not s["creditor_id"] or s["expected_status"] == "duplicate_blocked":
            continue
        if suppliers[s["creditor_id"]]["terms_ref"] == "AMBIGUOUS_30_EOM":
            assert s["expected_due"] is None and "ambiguous_terms" in lab["seeded_problems"]
        else:
            assert s["expected_due"], lab["file_name"]
            assert sum(Decimal(p["share"]) for p in s["expected_due"]) <= 1


def test_history_payments_are_consistent(gen):
    inv = {h["ap_doc_id"]: h for h in gen["seed"]["history_invoices"]}
    paid = defaultdict(Decimal)
    for p in gen["seed"]["history_payments"]:
        assert sum(money(a["amount"]) for a in p["allocations"]) == money(p["amount"])
        for a in p["allocations"]:
            assert inv[a["ap_doc_id"]]["creditor_id"] == p["creditor_id"]
            paid[a["ap_doc_id"]] += money(a["amount"])
    for i, h in inv.items():
        assert paid[i] == money(h["amount_paid"]) <= money(h["total"])


def test_history_sql_passes_the_lint(gen):
    sql = (gen["out"] / "S002__history.sql").read_text(encoding="utf-8")
    assert sql == (ROOT / "db" / "seed" / "S002__history.sql").read_text(encoding="utf-8"), \
        "db/seed/S002__history.sql is stale: run python tools/gen/build.py"
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_sql.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="PDF and image bytes differ on Windows (fonts and line endings); "
                    "the CI on Linux checks this")
def test_generation_is_deterministic(gen, tmp_path):
    build(tmp_path)
    rows_again = list(csv.DictReader((tmp_path / "manifest.csv").open(encoding="utf-8")))
    # Same files, same labels, same story: everything except the pixels of the scanned PDFs.
    assert [r["file"] for r in rows_again] == [r["file"] for r in gen["manifest"]]
    assert [{k: v for k, v in r.items() if k not in ("bytes", "sha256")} for r in rows_again] == \
        [{k: v for k, v in r.items() if k not in ("bytes", "sha256")} for r in gen["manifest"]]
    for lp in (tmp_path / "labels").rglob("*.json"):  # a label also carries its file's sha256: checked below
        lab = {k: v for k, v in json.loads(lp.read_text(encoding="utf-8")).items() if k != "sha256"}
        assert lab == {k: v for k, v in gen["labels"][lab["file_name"]].items() if k != "sha256"}, lab["file_name"]
    # Byte-identical, except scanned PDFs: their rotate/blur steps in OpenCV can round one grey level
    # differently run to run on some machines (seen on the GitHub runner), so those are compared by
    # what they show: same pages, and near-identical pixels.
    first = {r["file"]: r for r in gen["manifest"]}
    for r in rows_again:
        if r["render"] != "scan_pdf":
            assert r["sha256"] == first[r["file"]]["sha256"], r["file"]
            continue
        a = pymupdf.open(tmp_path / "uploads" / r["file"])
        b = pymupdf.open(gen["out"] / "uploads" / r["file"])
        assert a.page_count == b.page_count, r["file"]
        for pa, pb in zip(a, b):
            ia = np.frombuffer(pa.get_pixmap(dpi=50, colorspace=pymupdf.csGRAY).samples, dtype=np.uint8)
            ib = np.frombuffer(pb.get_pixmap(dpi=50, colorspace=pymupdf.csGRAY).samples, dtype=np.uint8)
            assert ia.shape == ib.shape, r["file"]
            assert np.abs(ia.astype(np.int16) - ib.astype(np.int16)).mean() < 2, r["file"]
