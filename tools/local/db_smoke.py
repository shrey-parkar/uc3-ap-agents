"""Check every SQL statement of the books layer and the jobs against the LIVE database, without
changing anything:

  python tools/local/db_smoke.py

1. Each SQL_* constant is compiled by SQL Server itself (sp_describe_undeclared_parameters): wrong
   table or column names, type clashes and T-SQL mistakes show up here. Nothing is executed.
2. One audit row is written inside a transaction and rolled back: proves your write access.

Needs .env.local (python dev.py setup), ODBC Driver 18 and `az login`. Run it after pulling SQL changes.
"""
from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("services/common", "services/worker", "services/api", "tools/eval"):
    sys.path.insert(0, str(ROOT / p))

MODULES = [
    "uc3common.books.documents", "uc3common.books.invoices", "uc3common.books.reviews",
    "uc3common.books.batches", "uc3common.books.approvals", "uc3common.books.payments",
    "uc3jobs.readers", "uc3jobs.followup.housekeeping", "uc3jobs.followup.reminders",
    "uc3jobs.payment.inputs", "app.db_review", "app.dashboard", "export", "uc3common.books.masterdata",
    "uc3jobs.invoice", "app.routes_more",
]
# "the type of @p1 cannot be worked out" is fine: the driver sends a typed value at run time.
DEDUCE_ERRORS = ("11503", "11508", "11510", "11512", "11513", "11529")


def statements():
    for name in MODULES:
        mod = importlib.import_module(name)
        for attr, value in sorted(vars(mod).items()):
            if not attr.startswith(("SQL_", "_SQL_")):
                continue
            items = value.items() if isinstance(value, dict) else [(None, value)]
            for key, sql in items:
                if isinstance(sql, str):
                    yield f"{name}.{attr}" + (f"[{key}]" if key else ""), sql


def full_statement(label: str, sql: str) -> str:
    """`SQL_*_EXTRA` / `SQL_TOUCH` constants are pieces that books.base.move_status appends to
    `UPDATE <table> SET <status column> = ?<piece> WHERE <key> = ?`; compile them inside that statement.
    The status column is the last part of the status-machine name (intake.files → processing_status)."""
    if not sql.lstrip().startswith(","):
        return sql
    name = label.rsplit(".", 1)[-1]
    if "INV" in name or ".invoices." in label:
        table, key = "accounting.invoices", "invoice_id"
    elif "FILE" in name:
        table, key = "intake.files", "file_id"
    elif "DOC" in name:
        table, key = "intake.documents", "document_id"
    else:
        table, key = "workflow.batch_versions", "batch_version_id"
    return f"UPDATE {table} SET {status_column(table)} = ?{sql} WHERE {key} = ?"


def status_column(table: str) -> str:
    """From books/status_machines.json, exactly as books.base.move_status works it out."""
    import json

    from uc3common import books

    machines = json.loads((Path(books.__file__).parent / "status_machines.json").read_text(encoding="utf-8"))["machines"]
    cols = [m.rsplit(".", 1)[1] for m in machines if m.rsplit(".", 1)[0] == table]
    return cols[0] if cols else "status"


def numbered(sql: str) -> str:
    n = 0

    def repl(_):
        nonlocal n
        n += 1
        return f"@p{n}"

    return re.sub(r"\?", repl, sql)


def describe_call(sql: str) -> str:
    return "EXEC sp_describe_undeclared_parameters @tsql = N'" + numbered(sql).replace("'", "''") + "'"



def main() -> int:
    from uc3common.settings import get_settings
    from uc3common.sql import connect

    s = get_settings()
    if not s.sql_server:
        print("SQL_SERVER is empty: run python dev.py setup and fill .env.local")
        return 2
    conn = connect(s)
    conn.autocommit = False
    cur = conn.cursor()
    ok = soft = 0
    bad: list[tuple[str, str]] = []
    for label, sql in statements():
        try:
            # The statement goes in as an N'…' literal: the procedure demands nvarchar(max), and some drivers
            # (mssql-python) send plain ASCII text as varchar, which it refuses.
            cur.execute(describe_call(full_statement(label, sql)))
            cur.fetchall()
            ok += 1
        except Exception as exc:  # report and continue
            text = str(exc)
            if any(code in text for code in DEDUCE_ERRORS):
                soft += 1
            else:
                bad.append((label, re.sub(r"\s+", " ", text)[:300]))
    print(f"compiled by SQL Server: {ok} ok, {soft} ok (parameter type decided at run time), {len(bad)} failed")
    for label, text in bad:
        print(f"  FAIL {label}: {text}")

    try:
        cur.execute("INSERT INTO audit.audit_events (actor_type, actor_id, action, outcome) VALUES ('system', 'db_smoke', 'smoke.test', 'ok')")
        cur.execute("SELECT COUNT(*) FROM audit.audit_events WHERE actor_id = 'db_smoke'")
        seen = cur.fetchone()[0]
        conn.rollback()
        cur.execute("SELECT COUNT(*) FROM audit.audit_events WHERE actor_id = 'db_smoke'")
        after = cur.fetchone()[0]
        print(f"write test: wrote 1 row (saw {seen}), rolled back (now {after})")
    except Exception as exc:
        conn.rollback()
        bad.append(("write test", str(exc)[:300]))
        print(f"  FAIL write test: {str(exc)[:300]}")
    conn.close()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
