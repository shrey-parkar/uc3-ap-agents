"""SQL, status machines, flags and schemas must agree with each other."""
import json
import re
import subprocess
import sys
from pathlib import Path

import jsonschema
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = sorted((ROOT / "db" / "migrations").glob("V*.sql"))
MACHINES = json.loads((ROOT / "data" / "master" / "status_machines.json").read_text(encoding="utf-8"))["machines"]
FLAGS = json.loads((ROOT / "data" / "master" / "flags.json").read_text(encoding="utf-8"))


def table_bodies():
    text = "\n".join(p.read_text(encoding="utf-8") for p in MIGRATIONS)
    for m in re.finditer(r"CREATE TABLE ([a-z_]+\.[a-z_]+) \((.*?)\n\);", text, re.S):
        yield m.group(1), m.group(2)


def check_list(body, column):
    m = re.search(rf"CHECK \({column} IN \(([^)]*)\)\)", body)
    assert m, f"no CHECK list for {column}"
    return re.findall(r"'([a-z_A-Z]+)'", m.group(1))


def test_sql_lint_passes():
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "check_sql.py")], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout


def test_status_machines_match_sql_checks():
    bodies = dict(table_bodies())
    for key, machine in MACHINES.items():
        table, column = key.rsplit(".", 1)
        assert table in bodies, table
        assert sorted(check_list(bodies[table], column)) == sorted(machine["states"]), key
        for t in machine["transitions"]:
            assert t["from"] in machine["states"] and t["to"] in machine["states"], (key, t)


def test_recon_difference_types_match_sql():
    bodies = dict(table_bodies())
    sql_types = check_list(bodies["workflow.recon_differences"], "diff_type")
    assert sorted(sql_types) == sorted(d["code"] for d in FLAGS["reconciliation_difference_types"])


def test_review_severity_matches_flag_catalogue():
    bodies = dict(table_bodies())
    assert sorted(check_list(bodies["workflow.review_items"], "severity")) == sorted(FLAGS["severity_levels"])


def _registry():
    resources = []
    for name in ["extraction.schema.json", "label.schema.json"]:
        schema = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
        resources.append((schema["$id"], Resource.from_contents(schema)))
    return Registry().with_resources(resources)


def _validator(name):
    schema = json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, registry=_registry(),
                                           format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)


def test_extraction_example_is_valid():
    example = json.loads((ROOT / "schemas" / "examples" / "extraction_invoice_ff0457.json").read_text(encoding="utf-8"))
    _validator("extraction.schema.json").validate(example)


def test_extraction_example_matches_master_data():
    example = json.loads((ROOT / "schemas" / "examples" / "extraction_invoice_ff0457.json").read_text(encoding="utf-8"))
    cr001 = json.loads((ROOT / "data" / "master" / "suppliers.json").read_text(encoding="utf-8"))[0]
    assert example["supplier"]["trn"] == cr001["trn"]
    assert example["supplier"]["bank_iban_on_document"] == cr001["bank"]["iban"]


def test_extraction_schema_rejects_float_money():
    example = json.loads((ROOT / "schemas" / "examples" / "extraction_invoice_ff0457.json").read_text(encoding="utf-8"))
    example["amounts"]["total"] = 189.0
    errors = list(_validator("extraction.schema.json").iter_errors(example))
    assert errors


def test_label_example_is_valid():
    example = json.loads((ROOT / "schemas" / "examples" / "label_rescan_photo.json").read_text(encoding="utf-8"))
    _validator("label.schema.json").validate(example)


def test_label_flags_exist_in_catalogue():
    codes = {f["code"] for f in FLAGS["flags"]}
    example = json.loads((ROOT / "schemas" / "examples" / "label_rescan_photo.json").read_text(encoding="utf-8"))
    for seg in example["segments"]:
        assert set(seg.get("expected_flags", [])) <= codes
