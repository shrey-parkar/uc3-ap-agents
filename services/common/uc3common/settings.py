"""Settings come from environment variables: set by Bicep in Azure, by `.env.local` on a laptop.

None of these is a secret. Secrets (keys, the Gmail app password, the login signing key) are read
from the environment only at the moment they are used (uc3common.auth), never stored here.
"""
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
    # Azure: new-documents. Laptops: new-documents-local (set in .env.local), so the deployed
    # Invoice Agent never takes a laptop's uploads and the other way round.
    queue_name: str = field(default_factory=lambda: _env("QUEUE_NAME", "new-documents"))
    key_vault_uri: str = field(default_factory=lambda: _env("KEY_VAULT_URI"))
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL"))
    # One model (decided 20 Dec 2026): gpt-5-mini. Checks are done by validator code and people.
    model_deployment: str = field(default_factory=lambda: _env("MODEL_DEPLOYMENT", "gpt-5-mini"))
    docint_endpoint: str = field(default_factory=lambda: _env("DOCINT_ENDPOINT"))
    # Email through SMTP (Gmail, decided 20 Dec 2026). The app password is a secret: auth.smtp_password().
    smtp_host: str = field(default_factory=lambda: _env("SMTP_HOST", "smtp.gmail.com"))
    smtp_port: int = field(default_factory=lambda: int(_env("SMTP_PORT", "587") or "587"))
    smtp_user: str = field(default_factory=lambda: _env("SMTP_USER"))
    email_sender: str = field(default_factory=lambda: _env("EMAIL_SENDER"))
    email_allow_list_raw: str = field(default_factory=lambda: _env("EMAIL_ALLOW_LIST"))
    # Links in emails point here (Azure: the web app URL; laptop: http://localhost:5173).
    web_url: str = field(default_factory=lambda: _env("WEB_URL", "http://localhost:5173"))
    payment_queue_name: str = field(default_factory=lambda: _env("PAYMENT_QUEUE_NAME", "payment-runs"))
    mock_accounting_url: str = field(default_factory=lambda: _env("MOCK_ACCOUNTING_URL", "http://localhost:8101"))
    mock_stock_url: str = field(default_factory=lambda: _env("MOCK_STOCK_URL", "http://localhost:8102"))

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
