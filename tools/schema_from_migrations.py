"""Read the 20 tables (columns, types, foreign keys) from db/migrations/V*.sql.

Used by tests/test_books_sql.py to check every SQL statement in the books layer, the agents and the
API against the real table design, without a database. Also prints a summary:

    python tools/schema_from_migrations.py
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _statements(body: str) -> list[str]:
    out, cur, depth = [], "", 0
    for raw in body.split("\n"):
        code = raw.split("--", 1)[0].rstrip()
        if not code.strip():
            continue
        cur += " " + code.strip()
        depth += code.count("(") - code.count(")")
        if depth <= 0 and cur.strip().endswith(","):
            out.append(cur.strip().rstrip(","))
            cur, depth = "", 0
    if cur.strip():
        out.append(cur.strip().rstrip(","))
    return out


def read_schema(root: Path = ROOT) -> dict[str, dict[str, str]]:
    """{'schema.table': {'column': 'TYPE', ...}} for every CREATE TABLE in the migrations."""
    tables: dict[str, dict[str, str]] = {}
    for f in sorted((root / "db" / "migrations").glob("V*.sql")):
        sql = f.read_text(encoding="utf-8")
        for m in re.finditer(r"CREATE TABLE\s+(\w+\.\w+)\s*\((.*?)\n\);", sql, re.S):
            cols: dict[str, str] = {}
            for s in _statements(m.group(2)):
                head = s.split()[0].upper()
                if head in ("CONSTRAINT", "PRIMARY", "UNIQUE", "CHECK", "FOREIGN", "INDEX"):
                    continue
                computed = re.match(r"(\w+)\s+AS\s", s)
                if computed:
                    cols[computed.group(1)] = "COMPUTED"
                    continue
                cm = re.match(r"(\w+)\s+([A-Za-z0-9]+(?:\s*\([^)]*\))?)", s)
                if cm:
                    cols[cm.group(1)] = cm.group(2).upper().replace(" ", "")
            tables[m.group(1)] = cols
    return tables


def sqlglot_schema(root: Path = ROOT) -> dict:
    """Nested mapping for sqlglot: {schema: {table: {column: type}}}."""
    nested: dict = {}
    for full, cols in read_schema(root).items():
        sch, tbl = full.split(".")
        nested.setdefault(sch, {})[tbl] = {c: ("VARCHAR" if t == "COMPUTED" else t) for c, t in cols.items()}
    return nested


if __name__ == "__main__":
    s = read_schema()
    for t, cols in s.items():
        print(f"{t}: {len(cols)} columns")
    print(f"{len(s)} tables")
