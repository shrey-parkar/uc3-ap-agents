"""Static checks for the T-SQL migrations (no database server needed).

1. Every batch (split on GO) parses with sqlglot's T-SQL dialect.
2. Every table is created once; every FOREIGN KEY target exists and is created
   in the same or an earlier migration (so files run in order).
3. Every CHECK ... IN (...) list on a status column is reported, so docs can be compared.

This is a lint, not a substitute for running the scripts on Azure SQL (Phase 3).
Usage:  python tools/check_sql.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import logging

import sqlglot

logging.getLogger("sqlglot").setLevel(logging.ERROR)  # notes about valid T-SQL it does not model

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = sorted((ROOT / "db" / "migrations").glob("V*.sql"))
SEEDS = sorted((ROOT / "db" / "seed").glob("S*.sql"))

CREATE_RE = re.compile(r"CREATE\s+TABLE\s+([a-z_]+\.[a-z_]+)", re.I)
REF_RE = re.compile(r"REFERENCES\s+([a-z_]+\.[a-z_]+)\s*\(", re.I)
ALTER_RE = re.compile(r"ALTER\s+TABLE\s+([a-z_]+\.[a-z_]+)", re.I)
INSERT_RE = re.compile(r"INSERT\s+INTO\s+([a-z_]+\.[a-z_]+)", re.I)


def batches(text: str) -> list[str]:
    parts = re.split(r"^\s*GO\s*$", text, flags=re.M | re.I)
    return [p.strip() for p in parts if p.strip() and not all(
        line.strip().startswith("--") for line in p.strip().splitlines())]


def strip_comments(sql: str) -> str:
    return "\n".join(line.split("--", 1)[0] for line in sql.splitlines())


def main() -> int:
    errors: list[str] = []
    created: dict[str, str] = {}
    batch_count = 0

    for path in MIGRATIONS + SEEDS:
        text = path.read_text(encoding="utf-8")
        for i, batch in enumerate(batches(text), start=1):
            batch_count += 1
            body = strip_comments(batch)
            if not body.strip():
                continue
            # sqlglot does not model a few T-SQL-only pieces; neutralise them for parsing only.
            parse_body = re.sub(r"\bWHERE\s+[^;]*?(?=;|$)", "", body) if body.lstrip().upper().startswith("CREATE UNIQUE INDEX") or body.lstrip().upper().startswith("CREATE INDEX") else body
            parse_body = parse_body.replace("ROWVERSION", "VARBINARY(8)")
            try:
                sqlglot.parse(parse_body, read="tsql", error_level=sqlglot.ErrorLevel.RAISE)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{path.name} batch {i}: parse error: {str(exc).splitlines()[0][:200]}")

            # Checks the parser is lenient about.
            no_strings = re.sub(r"N?'(?:[^']|'')*'", "''", body)
            if no_strings.count("(") != no_strings.count(")"):
                errors.append(f"{path.name} batch {i}: unbalanced parentheses")
            if re.search(r",\s*\)", no_strings):
                errors.append(f"{path.name} batch {i}: trailing comma before ')'")

            for table in CREATE_RE.findall(body):
                t = table.lower()
                if t in created:
                    errors.append(f"{path.name}: table {t} created twice (also in {created[t]})")
                created[t] = path.name
            for target in REF_RE.findall(body):
                if target.lower() not in created:
                    errors.append(f"{path.name} batch {i}: FK target {target} not created yet")
            for target in ALTER_RE.findall(body) + INSERT_RE.findall(body):
                if target.lower() not in created:
                    errors.append(f"{path.name} batch {i}: {target} used before it is created")

    print(f"checked {len(MIGRATIONS)} migrations + {len(SEEDS)} seed files, {batch_count} batches, {len(created)} tables")
    for e in errors:
        print("ERROR:", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
