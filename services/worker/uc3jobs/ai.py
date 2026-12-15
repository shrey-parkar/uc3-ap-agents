"""Thin REST clients for the models and Document Intelligence, using Entra tokens only."""
from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from uc3common.identity import SCOPE_COGNITIVE, bearer

DOCINT_API_VERSION = "2024-11-30"


@dataclass(frozen=True)
class ModelReply:
    text: str
    tokens_in: int
    tokens_cached: int
    tokens_out: int
    latency_ms: int


def parse_responses_output(body: dict) -> tuple[str, int, int, int]:
    """Extract the reply text and token usage from a Responses API body."""
    text_parts: list[str] = []
    for item in body.get("output", []):
        if item.get("type") == "message":
            for part in item.get("content", []):
                if part.get("type") in ("output_text", "text"):
                    text_parts.append(part.get("text", ""))
    usage = body.get("usage") or {}
    cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0) or 0
    return "".join(text_parts).strip(), int(usage.get("input_tokens", 0)), int(cached), int(usage.get("output_tokens", 0))


def ask(base_url: str, deployment: str, prompt: str, client_id: str | None = None,
        effort: str = "low", max_output_tokens: int = 400, timeout: int = 60) -> ModelReply:
    started = time.perf_counter()
    resp = requests.post(
        base_url.rstrip("/") + "/responses",
        headers={"Authorization": f"Bearer {bearer(SCOPE_COGNITIVE, client_id)}"},
        json={"model": deployment, "input": prompt, "reasoning": {"effort": effort},
              "max_output_tokens": max_output_tokens},
        timeout=timeout,
    )
    resp.raise_for_status()
    text, t_in, t_cached, t_out = parse_responses_output(resp.json())
    return ModelReply(text, t_in, t_cached, t_out, round((time.perf_counter() - started) * 1000))


def analyze_read(endpoint: str, pdf: bytes, client_id: str | None = None, timeout_s: int = 120) -> dict:
    """Run the prebuilt-read model and return {'pages': n, 'chars': n}."""
    headers = {"Authorization": f"Bearer {bearer(SCOPE_COGNITIVE, client_id)}"}
    url = f"{endpoint.rstrip('/')}/documentintelligence/documentModels/prebuilt-read:analyze"
    resp = requests.post(url, params={"api-version": DOCINT_API_VERSION},
                         headers={**headers, "Content-Type": "application/pdf"}, data=pdf, timeout=60)
    resp.raise_for_status()
    op_url = resp.headers["Operation-Location"]
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        time.sleep(2)
        poll = requests.get(op_url, headers=headers, timeout=30)
        poll.raise_for_status()
        body = poll.json()
        status = body.get("status")
        if status == "succeeded":
            result = body.get("analyzeResult", {})
            return {"pages": len(result.get("pages", [])), "chars": len(result.get("content", ""))}
        if status == "failed":
            raise RuntimeError(f"analysis failed: {body.get('error', {}).get('code', 'unknown')}")
    raise TimeoutError("Document Intelligence did not finish in time")
