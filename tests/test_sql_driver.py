"""uc3common.sql picks ODBC 18, then ODBC 17, then mssql-python, and builds a connection string each accepts."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "common"))
from uc3common import sql  # noqa: E402

S = SimpleNamespace(sql_server="srv.database.windows.net", sql_database="uc3ap")


@pytest.mark.parametrize("odbc, mssql, pref, expected", [
    ("ODBC Driver 18 for SQL Server", True, None, ("pyodbc", "ODBC Driver 18 for SQL Server")),
    ("ODBC Driver 17 for SQL Server", True, None, ("pyodbc", "ODBC Driver 17 for SQL Server")),
    (None, True, None, ("mssql-python", None)),
    ("ODBC Driver 18 for SQL Server", True, "mssql-python", ("mssql-python", None)),
])
def test_choose_driver(monkeypatch, odbc, mssql, pref, expected):
    monkeypatch.setattr(sql, "_odbc_driver", lambda: odbc)
    monkeypatch.setattr(sql, "_has_mssql_python", lambda: mssql)
    assert sql.choose_driver(pref) == expected


def test_no_driver_says_what_to_do(monkeypatch):
    monkeypatch.setattr(sql, "_odbc_driver", lambda: None)
    monkeypatch.setattr(sql, "_has_mssql_python", lambda: False)
    with pytest.raises(sql.NoSqlDriver, match="pip install mssql-python"):
        sql.choose_driver()
    with pytest.raises(sql.NoSqlDriver):
        sql.choose_driver("pyodbc")


def test_connection_strings():
    odbc = sql.connection_string(S, "ODBC Driver 18 for SQL Server")
    assert odbc.startswith("Driver={ODBC Driver 18 for SQL Server};") and "Connection Timeout=30" in odbc
    plain = sql.connection_string(S, None)
    # mssql-python rejects Driver and unknown keywords such as Connection Timeout
    assert "Driver" not in plain and "Timeout" not in plain and "Server=tcp:srv.database.windows.net,1433;" in plain
    assert sql.token_struct("ab") == b"\x04\x00\x00\x00a\x00b\x00"
