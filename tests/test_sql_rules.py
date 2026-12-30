"""SQL Server rules that a syntax check misses (found by db-check against the live database, 21 Dec 2026)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("services/common", "services/worker", "services/api", "tools", "tools/eval", "tools/local"):
    sys.path.insert(0, str(ROOT / p))

import db_smoke  # noqa: E402
import sqlglot  # noqa: E402


def triggered_tables() -> set[str]:
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "db" / "migrations").glob("V*.sql")))
    return {m.lower() for m in re.findall(r"CREATE\s+(?:OR\s+ALTER\s+)?TRIGGER\s+\S+\s+ON\s+([\w.]+)", text, re.I)}


def all_sql() -> list[tuple[str, str]]:
    out = list(db_smoke.statements())
    for f in ("services/api/app/db.py", "services/worker/uc3jobs/audit.py"):
        text = (ROOT / f).read_text(encoding="utf-8")
        out += [(f, s) for s in re.findall(r'"((?:INSERT INTO|UPDATE)[^"]*)"', text)]
    return out


def test_no_output_without_into_on_tables_with_triggers():
    """'The target table … cannot have any enabled triggers if the statement contains an OUTPUT clause without INTO'."""
    trig = triggered_tables()
    assert {"workflow.batch_versions", "workflow.approvals"} <= trig
    bad = []
    for label, sql in all_sql():
        m = re.match(r"\s*(?:INSERT\s+INTO|UPDATE)\s+([\w.]+)", sql, re.I)
        if m and m.group(1).lower() in trig and re.search(r"\bOUTPUT\b", sql, re.I) and not re.search(r"\bOUTPUT\b.*\bINTO\b", sql, re.I | re.S):
            bad.append(label)
    assert bad == []


def test_status_pieces_use_real_columns():
    """Every piece, wrapped, names only columns that exist in the migrations."""
    from schema_from_migrations import read_schema

    schema = read_schema()
    for lab, sql in db_smoke.statements():
        if not sql.lstrip().startswith(","):
            continue
        full = db_smoke.full_statement(lab, sql)
        table = full.split()[1]
        cols = {c.lower() for c in schema[table]}
        sets = re.findall(r"(?:SET|,)\s*(\w+)\s*=", full)
        assert sets and all(c.lower() in cols for c in sets), (lab, sets)


def test_status_pieces_compile_inside_their_update():
    pieces = [(lab, sql) for lab, sql in db_smoke.statements() if sql.lstrip().startswith(",")]
    assert len(pieces) >= 13
    for lab, sql in pieces:
        full = db_smoke.full_statement(lab, sql)
        assert full.startswith("UPDATE ") and full.endswith("= ?"), lab
        if "intake.files" in full:
            assert "SET processing_status = ?" in full, lab  # the files table has no column called status
        sqlglot.parse_one(full, read="tsql")
        # and the wrapper the live check sends is valid T-SQL too
        sqlglot.parse_one(db_smoke.describe_call(full), read="tsql")
