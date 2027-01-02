"""How apps sign in to Storage, the models and Document Intelligence, and the email password.

UC3_AUTH_MODE (set by Bicep from infra/config.env, or in `.env.local` on a laptop):
  identity  managed identity (Azure) or `az login` (laptop) + Entra token (needs role assignments)
  keys      service key from a Container Apps secret (Azure) or `.env.local` (laptop), as an
            environment variable (STORAGE_ACCOUNT_KEY, OPENAI_API_KEY, DOCINT_KEY)

Email (SMTP, Gmail) always signs in with SMTP_USER + the app password SMTP_PASSWORD, in both modes.
SQL always uses Entra (managed identity in Azure, `az login` on a laptop), in both modes.

Key values are read from the environment only when a request is made. They are never stored in
Settings, returned by any function other than as an HTTP header or SDK credential, logged, or put
in an error message.
"""
from __future__ import annotations

import os

from .identity import SCOPE_COGNITIVE, bearer, credential

MODES = ("identity", "keys")


class MissingKey(RuntimeError):
    """A key the app needs in keys mode is not configured (the message names it, never a value)."""


def mode() -> str:
    value = os.environ.get("UC3_AUTH_MODE", "identity").strip().lower() or "identity"
    if value not in MODES:
        raise ValueError(f"UC3_AUTH_MODE must be one of {MODES}, not {value!r}")
    return value


def keys_mode() -> bool:
    return mode() == "keys"


def _key(env_name: str) -> str:
    value = os.environ.get(env_name, "").strip()
    if not value:
        raise MissingKey(f"{env_name} is not set for this app. Azure: redeploy with ./scripts/deploy.sh apps. "
                         f"Laptop: add it to your .env.local (docs/LOCAL_RUN.md).")
    return value


# ---------------------------------------------------------------- Storage (Blob and Queue)

def storage_credential(account_name: str, client_id: str | None = None):
    """Credential for BlobServiceClient / QueueClient."""
    if keys_mode():
        from azure.core.credentials import AzureNamedKeyCredential

        return AzureNamedKeyCredential(account_name, _key("STORAGE_ACCOUNT_KEY"))
    return credential(client_id)


# ---------------------------------------------------------------- Foundry models and Document Intelligence

def openai_headers(client_id: str | None = None) -> dict[str, str]:
    """Headers for the Foundry OpenAI v1 endpoint (Responses API)."""
    if keys_mode():
        return {"api-key": _key("OPENAI_API_KEY")}
    return {"Authorization": f"Bearer {bearer(SCOPE_COGNITIVE, client_id)}"}


def docint_headers(client_id: str | None = None) -> dict[str, str]:
    """Headers for Document Intelligence."""
    if keys_mode():
        return {"Ocp-Apim-Subscription-Key": _key("DOCINT_KEY")}
    return {"Authorization": f"Bearer {bearer(SCOPE_COGNITIVE, client_id)}"}


# ---------------------------------------------------------------- Email (SMTP)

def smtp_password() -> str:
    """The Gmail app password (Container Apps secret in Azure, `.env.local` on a laptop)."""
    return _key("SMTP_PASSWORD")
