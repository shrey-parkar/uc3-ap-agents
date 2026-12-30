"""Azure SQL connections with an Entra token (no SQL password exists).

Two drivers work, chosen automatically (or by SQL_DRIVER = pyodbc | mssql-python):
  pyodbc + ODBC Driver 18 (or 17)   the containers in Azure, and laptops that have the ODBC driver
  mssql-python                      Microsoft's driver that installs with pip alone: no admin rights,
                                    no ODBC driver (laptops where installing ODBC is not allowed)
Both take the same token, the same `?` parameters and return the same rows, so the books layer and
the agents do not care which one is used.
"""
from __future__ import annotations

import os
import struct

from .identity import SCOPE_SQL, bearer
from .settings import Settings

SQL_COPT_SS_ACCESS_TOKEN = 1256  # pre-connect attribute for the Entra token (both drivers)
ODBC_DRIVERS = ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server")


class NoSqlDriver(RuntimeError):
    pass


def token_struct(token: str) -> bytes:
    """The token as UTF-16-LE bytes prefixed with their length (the format both drivers expect)."""
    raw = token.encode("utf-16-le")
    return struct.pack(f"<I{len(raw)}s", len(raw), raw)


def _odbc_driver() -> str | None:
    try:
        import pyodbc
    except Exception:
        return None
    installed = set(pyodbc.drivers())
    return next((d for d in ODBC_DRIVERS if d in installed), None)


def _has_mssql_python() -> bool:
    try:
        import mssql_python  # noqa: F401
    except Exception:
        return False
    return True


def choose_driver(preference: str | None = None) -> tuple[str, str | None]:
    """('pyodbc', odbc driver name) or ('mssql-python', None)."""
    pref = (preference or os.environ.get("SQL_DRIVER") or "auto").strip().lower()
    if pref in ("auto", "pyodbc"):
        odbc = _odbc_driver()
        if odbc:
            return "pyodbc", odbc
        if pref == "pyodbc":
            raise NoSqlDriver("SQL_DRIVER=pyodbc but no ODBC Driver 18/17 for SQL Server is installed.")
    if pref in ("auto", "mssql-python", "mssql_python") and _has_mssql_python():
        return "mssql-python", None
    raise NoSqlDriver("No SQL Server driver found. Either install ODBC Driver 18 for SQL Server, or run "
                      "`pip install mssql-python` (no admin rights needed).")


def connection_string(settings: Settings, odbc_driver: str | None) -> str:
    """pyodbc names the ODBC driver; mssql-python picks its own and allows only known keywords
    (no Driver, no Connection Timeout: its timeout is an argument)."""
    base = (f"Server=tcp:{settings.sql_server},1433;Database={settings.sql_database};"
            "Encrypt=yes;TrustServerCertificate=no;")
    if odbc_driver:
        return f"Driver={{{odbc_driver}}};{base}Connection Timeout=30;"
    return base


def connect(settings: Settings, client_id: str | None = None):
    kind, odbc = choose_driver()
    token = {SQL_COPT_SS_ACCESS_TOKEN: token_struct(bearer(SCOPE_SQL, client_id))}
    if kind == "pyodbc":
        import pyodbc  # imported lazily so unit tests run without any driver

        return pyodbc.connect(connection_string(settings, odbc), attrs_before=token)
    import mssql_python

    return mssql_python.connect(connection_string(settings, None), attrs_before=token)
