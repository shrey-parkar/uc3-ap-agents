"""Settings come from environment variables set by Bicep. None of them is a secret."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    service_name: str = field(default_factory=lambda: _env("SERVICE_NAME", "local"))
    image_tag: str = field(default_factory=lambda: _env("IMAGE_TAG", "dev"))
    sql_server: str = field(default_factory=lambda: _env("SQL_SERVER"))
    sql_database: str = field(default_factory=lambda: _env("SQL_DATABASE"))
    storage_account: str = field(default_factory=lambda: _env("STORAGE_ACCOUNT"))
    queue_name: str = field(default_factory=lambda: _env("QUEUE_NAME", "new-documents"))
    key_vault_uri: str = field(default_factory=lambda: _env("KEY_VAULT_URI"))
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL"))
    worker_deployment: str = field(default_factory=lambda: _env("WORKER_DEPLOYMENT", "gpt-5-mini"))
    reasoner_deployment: str = field(default_factory=lambda: _env("REASONER_DEPLOYMENT", "gpt-5.4-mini"))
    docint_endpoint: str = field(default_factory=lambda: _env("DOCINT_ENDPOINT"))
    acs_endpoint: str = field(default_factory=lambda: _env("ACS_ENDPOINT"))
    email_sender: str = field(default_factory=lambda: _env("EMAIL_SENDER"))
    email_allow_list_raw: str = field(default_factory=lambda: _env("EMAIL_ALLOW_LIST"))

    @property
    def email_allow_list(self) -> list[str]:
        return [a.strip().lower() for a in self.email_allow_list_raw.replace(",", ";").split(";") if a.strip()]

    @property
    def blob_url(self) -> str:
        return f"https://{self.storage_account}.blob.core.windows.net"

    @property
    def queue_url(self) -> str:
        return f"https://{self.storage_account}.queue.core.windows.net"


def get_settings() -> Settings:
    return Settings()
