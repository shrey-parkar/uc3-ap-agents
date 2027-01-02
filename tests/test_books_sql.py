"""Every SQL statement written as a module constant (SQL_*) in the books layer, the agents and the API
is parsed as T-SQL and checked against the 20 tables in db/migrations: tables and columns must exist.

No database needed. A live check of the same statements: tools/local/db_smoke.py (rolls back).
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify

ROOT = Path(__file__).resolve().parents[1]
for p in ("services/common", "services/worker", "services/api", "tools", "tools/eval"):
    sys.path.insert(0, str(ROOT / p))

from schema_from_migrations import read_schema, sqlglot_schema  # noqa: E402

MODULES = [
    "uc3common.books.documents", "uc3common.books.invoices", "uc3common.books.reviews",
    "uc3common.books.batches", "uc3common.books.approvals", "uc3common.books.payments",
    "uc3jobs.readers", "uc3jobs.followup.housekeeping", "uc3jobs.followup.reminders",
    "uc3jobs.payment.inputs", "app.db_review", "app.dashboard", "export", "uc3common.books.masterdata",
    "uc3jobs.invoice", "app.routes_more",
]
SCHEMA = read_schema(ROOT)
NESTED = sqlglot_schema(ROOT)


def _statements():
    out = []
    for name in MODULES:
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError:
            continue
        for attr, value in vars(mod).items():
            if not attr.startswith(("SQL_", "_SQL_")):
                continue
            items = value.items() if isinstance(value, dict) else [(None, value)]
            for key, sql in items:
                if isinstance(sql, str) and sql.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE", "WITH", "DELETE")):
                    out.append(pytest.param(sql, id=f"{name}.{attr}{'.' + key if key else ''}"))
    return out


def _table(t: exp.Table) -> str:
    return f"{t.db}.{t.name}"


def _check_table(name: str) -> None:
    assert name in SCHEMA, f"unknown table {name}"


@pytest.mark.parametrize("sql", _statements())
def test_sql_matches_the_table_design(sql: str) -> None:
    tree = sqlglot.parse_one(sql.replace("?", "@p"), read="tsql")
    for t in tree.find_all(exp.Table):
        if t.db:
            _check_table(_table(t))
    if isinstance(tree, exp.Insert):
        target = tree.this
        table = target.this if isinstance(target, exp.Schema) else target
        name = _table(table)
        _check_table(name)
        if isinstance(target, exp.Schema):
            for col in target.expressions:
                assert col.name in SCHEMA[name], f"{name} has no column {col.name}"
        return
    if isinstance(tree, exp.Update):
        name = _table(tree.this)
        for eq in tree.expressions:
            assert eq.this.name in SCHEMA[name], f"{name} has no column {eq.this.name}"
        where = tree.args.get("where")
        if where is not None:
            check = sqlglot.parse_one(f"SELECT 1 FROM {name} {where.sql(dialect='tsql')}", read="tsql")
            qualify(check, schema=NESTED, dialect="tsql", validate_qualify_columns=True)
        return
    qualify(tree, schema=NESTED, dialect="tsql", validate_qualify_columns=True)


def test_some_statements_were_found() -> None:
    assert len(_statements()) > 60
