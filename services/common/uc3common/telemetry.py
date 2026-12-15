"""Logging to stdout (Container Apps → Log Analytics) and, when configured, Application Insights."""
from __future__ import annotations

import logging
import os


def setup(service_name: str) -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format=f"%(asctime)s %(levelname)s {service_name} %(name)s: %(message)s",
    )
    # The Azure SDKs log full HTTP headers at INFO; keep them quiet.
    for noisy in ("azure.core.pipeline.policies.http_logging_policy", "azure.identity", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING"):
        try:
            from azure.monitor.opentelemetry import configure_azure_monitor

            os.environ.setdefault("OTEL_SERVICE_NAME", service_name)
            configure_azure_monitor()
        except Exception as exc:  # telemetry must never stop the service
            logging.getLogger(__name__).warning("Application Insights not configured: %s", type(exc).__name__)
    return logging.getLogger(service_name)
