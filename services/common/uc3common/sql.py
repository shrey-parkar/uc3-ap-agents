"""Azure SQL connections with an Entra token (no SQL password exists)."""
from __future__ import annotations

import struct

from .identity import SCOPE_SQL, bearer
from .settings import Settings

SQL_COPT_SS_ACCESS_TOKEN = 1256  # ODBC Driver 18 pre-connect attribute


def token_struct(token: str) -> bytes:
    """ODBC expects the token as UTF-16-LE bytes prefixed with their length."""
    raw = token.encode("utf-16-le")
    return struct.pack(f"<I{len(raw)}s", len(raw), raw)


def connect(settings: Settings, client_id: str | None = None):
    import pyodbc  # imported lazily so unit tests run without the ODBC driver

    conn_str = (
        "Driver={ODBC Driver 18 for SQL Server};"
        f"Server=tcp:{settings.sql_server},1433;"
        f"Database={settings.sql_database};"
        "Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30;"
    )
    return pyodbc.connect(
        conn_str, attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct(bearer(SCOPE_SQL, client_id))}
    )
