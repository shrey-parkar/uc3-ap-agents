"""Managed-identity credentials.

In Azure each container has one or two user-assigned identities; the client id says which one
to use. Locally (tests, a developer laptop) DefaultAzureCredential falls back to `az login`.
"""
from __future__ import annotations

import os
import threading
import time
from functools import lru_cache

from azure.core.credentials import TokenCredential

SCOPE_SQL = "https://database.windows.net/.default"
SCOPE_COGNITIVE = "https://cognitiveservices.azure.com/.default"


def running_in_azure() -> bool:
    # Container Apps sets IDENTITY_ENDPOINT for managed identity.
    return bool(os.environ.get("IDENTITY_ENDPOINT"))


@lru_cache(maxsize=8)
def credential(client_id: str | None = None) -> TokenCredential:
    """Credential for the given managed identity (default: AZURE_CLIENT_ID)."""
    from azure.identity import DefaultAzureCredential, ManagedIdentityCredential

    client_id = client_id or os.environ.get("AZURE_CLIENT_ID") or None
    if running_in_azure():
        return ManagedIdentityCredential(client_id=client_id)
    # On a laptop the token comes from `az` (Azure CLI). On Windows `az.cmd` can take more than the default
    # 10 seconds to start, so allow 60.
    return DefaultAzureCredential(exclude_interactive_browser_credential=True, process_timeout=60)


# Tokens are reused until 5 minutes before they expire (they last about an hour). Without this every API
# request and every database connection on a laptop starts `az` again: slow, and a slow start failed the
# request (seen 21 Dec 2026: "az account get-access-token … timed out after 10 seconds").
_TOKENS: dict[tuple[str, str | None], tuple[str, float]] = {}
_LOCK = threading.Lock()
REFRESH_BEFORE_S = 300


def bearer(scope: str, client_id: str | None = None) -> str:
    """A short-lived access token (never logged), cached per scope and identity."""
    key = (scope, client_id)
    now = time.time()
    with _LOCK:
        hit = _TOKENS.get(key)
        if hit and hit[1] - REFRESH_BEFORE_S > now:
            return hit[0]
    tok = credential(client_id).get_token(scope)
    with _LOCK:
        _TOKENS[key] = (tok.token, float(tok.expires_on))
    return tok.token
