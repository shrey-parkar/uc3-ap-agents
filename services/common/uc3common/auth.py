"""How apps sign in to Storage, the models, Document Intelligence and email.

UC3_AUTH_MODE (set by Bicep from infra/config.env):
  identity  managed identity + Entra token (needs role assignments)
  keys      service key from a Container Apps secret, injected as an environment variable
            (STORAGE_ACCOUNT_KEY, OPENAI_API_KEY, DOCINT_KEY, ACS_KEY)

SQL always uses the managed identity (uc3common.sql), in both modes.

Key values are read from the environment only when a request is made. They are never stored in
Settings, returned by any function other than as an HTTP header or SDK credential, logged, or put
in an error message.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from email.utils import formatdate
from urllib.parse import urlsplit

from .identity import SCOPE_COGNITIVE, SCOPE_COMMUNICATION, bearer, credential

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
        raise MissingKey(f"{env_name} is not set for this app (keys mode). Redeploy with ./scripts/deploy.sh apps.")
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


# ---------------------------------------------------------------- Communication Services (email)

def acs_hmac_headers(method: str, url: str, body: bytes, access_key: str, date: str | None = None) -> dict[str, str]:
    """HMAC-SHA256 request signing for Azure Communication Services.

    string-to-sign = METHOD \\n path?query \\n date;host;content-hash
    The body sent must be exactly `body` (the content hash covers it).
    """
    parts = urlsplit(url)
    path_and_query = parts.path + (f"?{parts.query}" if parts.query else "")
    date = date or formatdate(usegmt=True)
    content_hash = base64.b64encode(hashlib.sha256(body).digest()).decode()
    string_to_sign = f"{method.upper()}\n{path_and_query}\n{date};{parts.netloc};{content_hash}"
    signature = base64.b64encode(
        hmac.new(base64.b64decode(access_key), string_to_sign.encode("utf-8"), hashlib.sha256).digest()
    ).decode()
    return {
        "x-ms-date": date,
        "x-ms-content-sha256": content_hash,
        "Authorization": f"HMAC-SHA256 SignedHeaders=x-ms-date;host;x-ms-content-sha256&Signature={signature}",
    }


def acs_headers(method: str, url: str, body: bytes, client_id: str | None = None) -> dict[str, str]:
    """Headers for one ACS request: signed with the access key, or an Entra token."""
    if keys_mode():
        return acs_hmac_headers(method, url, body, _key("ACS_KEY"))
    return {"Authorization": f"Bearer {bearer(SCOPE_COMMUNICATION, client_id)}"}
