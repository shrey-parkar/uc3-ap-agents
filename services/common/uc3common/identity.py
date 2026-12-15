"""Managed-identity credentials.

In Azure each container has one or two user-assigned identities; the client id says which one
to use. Locally (tests, a developer laptop) DefaultAzureCredential falls back to `az login`.
"""
from __future__ import annotations

import os
from functools import lru_cache

from azure.core.credentials import TokenCredential

SCOPE_SQL = "https://database.windows.net/.default"
SCOPE_COGNITIVE = "https://cognitiveservices.azure.com/.default"
SCOPE_COMMUNICATION = "https://communication.azure.com/.default"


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
    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


def bearer(scope: str, client_id: str | None = None) -> str:
    """A short-lived access token (never logged)."""
    return credential(client_id).get_token(scope).token
