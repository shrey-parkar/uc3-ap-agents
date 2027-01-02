"""Shared helpers for every UC3 container: identity, SQL, settings, pricing, telemetry, books.

On a laptop (Stage A) importing this package first loads `.env.local` (uc3common.localenv), so every
service, job and tool reads its settings the same way it does in Azure.
"""
from .localenv import load_local_env as _load_local_env

_load_local_env()
