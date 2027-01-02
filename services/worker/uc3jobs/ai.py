"""The one model (gpt-5-mini, Azure AI Foundry, Responses API) and Document Intelligence.

- run_model(): one model task. Tools are plain Python functions offered through function calling
  (no MCP): the model asks for a tool by name, this code runs it and sends the result back, until the
  model gives its final answer. Every model round and every tool call is logged in agent.agent_calls.
- Retries with increasing delays on 429 / 5xx / timeouts (2, 4, 8, 16, 32 s; Retry-After respected).
- JSON answers are checked against a JSON schema; one retry with the error, then ModelError.
- analyze(): Document Intelligence with a cache in the `di-cache` container (keyed by file hash, model
  and pages), so a retried run never pays twice.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable

import requests

from uc3common.auth import docint_headers, openai_headers
from uc3common.pricing import call_cost_inr, di_cost_inr

DOCINT_API_VERSION = "2024-11-30"
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}
DELAYS = (2, 4, 8, 16, 32)


log = logging.getLogger(__name__)

class ModelError(RuntimeError):
    """The model could not give a valid answer (after retries)."""


@dataclass(frozen=True)
class ModelReply:
    text: str
    tokens_in: int
    tokens_cached: int
    tokens_out: int
    latency_ms: int


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    fn: Callable[..., Any]

    def spec(self) -> dict:
        return {"type": "function", "name": self.name, "description": self.description, "parameters": self.parameters}


@dataclass
class Usage:
    """Running totals for one agent run (written to agent.agent_runs at the end)."""
    tokens_in: int = 0
    tokens_out: int = 0
    cost_inr: Decimal = Decimal("0")
    di_pages: int = 0
    calls: list = field(default_factory=list)


# ---------------------------------------------------------------- HTTP with retries

def _sleep(seconds: float) -> None:  # replaced in tests
    time.sleep(seconds)


def _post(url: str, **kw) -> requests.Response:  # replaced in tests
    return requests.post(url, **kw)


def _get(url: str, **kw) -> requests.Response:  # replaced in tests
    return requests.get(url, **kw)


def with_retries(call: Callable[[], requests.Response], what: str) -> requests.Response:
    last: Exception | None = None
    for attempt, delay in enumerate((0, *DELAYS)):
        if delay:
            _sleep(delay)
        try:
            resp = call()
        except (requests.Timeout, requests.ConnectionError) as exc:
            last = exc
            continue
        if resp.status_code in RETRY_STATUS and attempt < len(DELAYS):
            ra = resp.headers.get("Retry-After")
            if ra and ra.isdigit() and int(ra) > delay:
                _sleep(min(int(ra), 60) - delay)
            last = RuntimeError(f"{what}: HTTP {resp.status_code}")
            continue
        resp.raise_for_status()
        return resp
    raise ModelError(f"{what} failed after retries: {type(last).__name__}: {last}")


# ---------------------------------------------------------------- Responses API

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


def function_calls(body: dict) -> list[dict]:
    return [i for i in body.get("output", []) if i.get("type") == "function_call"]


def _responses(settings, payload: dict, client_id: str | None, timeout: int) -> tuple[dict, int]:
    url = settings.openai_base_url.rstrip("/") + "/responses"
    started = time.perf_counter()
    resp = with_retries(lambda: _post(url, headers=openai_headers(client_id), json=payload, timeout=timeout),
                        "model call")
    return resp.json(), round((time.perf_counter() - started) * 1000)


def ask(base_url: str, deployment: str, prompt: str, client_id: str | None = None,
        effort: str = "low", max_output_tokens: int = 400, timeout: int = 60) -> ModelReply:
    """One plain question (used by the deployment proof)."""

    class _S:
        openai_base_url = base_url

    body, ms = _responses(_S, {"model": deployment, "input": prompt, "reasoning": {"effort": effort},
                               "max_output_tokens": max_output_tokens}, client_id, timeout)
    text, t_in, t_cached, t_out = parse_responses_output(body)
    return ModelReply(text, t_in, t_cached, t_out, ms)


def _validate(answer: Any, schema: dict | None) -> str | None:
    if schema is None:
        return None
    try:
        import jsonschema
    except ImportError:  # pragma: no cover - jsonschema is in the worker requirements
        return None
    try:
        jsonschema.validate(answer, schema)
    except jsonschema.ValidationError as exc:
        path = "/".join(str(p) for p in exc.absolute_path)
        return f"{exc.message} (at {path or 'top level'})"
    return None


def run_model(ctx, node: str, *, instructions: str, user_input: str | list, tools: list[Tool] | None = None,
              schema: dict | None = None, schema_name: str = "answer", effort: str = "low",
              max_output_tokens: int = 6000, max_rounds: int = 10, timeout: int = 120,
              fill_if_missing: dict | None = None, clean=None) -> Any:
    """One model task with optional tools and a JSON answer. ctx: uc3jobs.runctx.RunContext.
    Returns the parsed JSON (schema given) or the text.
    fill_if_missing: top-level parts the code can do without (e.g. the model's own `working`, which the
    validator recomputes anyway). If the model still leaves them out after the one retry, they are filled
    with these values instead of failing the whole file.
    clean: optional function answer -> answer run before the schema check, to repair harmless formatting
    (an empty string for "not printed", "9 kg" for a quantity). It never invents a value."""
    settings = ctx.settings
    tools = tools or []
    by_name = {t.name: t for t in tools}
    base_payload: dict = {"model": settings.model_deployment, "instructions": instructions,
                          "reasoning": {"effort": effort}, "max_output_tokens": max_output_tokens}
    if tools:
        base_payload["tools"] = [t.spec() for t in tools]
    if schema is not None:
        base_payload["text"] = {"format": {"type": "json_schema", "name": schema_name, "schema": schema, "strict": False}}
    first_input = user_input if isinstance(user_input, list) else [{"role": "user", "content": user_input}]
    payload = {**base_payload, "input": first_input}
    json_retry_done = False
    for _ in range(max_rounds):
        body, ms = _responses(settings, payload, ctx.client_id, timeout)
        text, t_in, t_cached, t_out = parse_responses_output(body)
        calls = function_calls(body)
        ctx.log_model(node, t_in, t_cached, t_out, ms, "ok")
        if calls:
            outputs = []
            for c in calls:
                outputs.append({"type": "function_call_output", "call_id": c.get("call_id"),
                                "output": json.dumps(ctx.run_tool(node, by_name, c.get("name"), c.get("arguments")),
                                                     default=str, ensure_ascii=False)})
            payload = {**base_payload, "previous_response_id": body.get("id"), "input": outputs}
            continue
        if schema is None:
            return text
        try:
            answer = json.loads(text)
            if clean is not None:
                try:
                    answer = clean(answer)
                except Exception:  # noqa: BLE001 - a cleaner that trips must never lose the answer
                    log.warning("%s: answer clean-up failed; checking the answer as given", node)
            problem = _validate(answer, schema)
        except json.JSONDecodeError as exc:
            answer, problem = None, f"not valid JSON: {exc.msg}"
        if problem is None:
            return answer
        if json_retry_done and fill_if_missing and isinstance(answer, dict):
            patched = {**{k: v for k, v in fill_if_missing.items() if k not in answer}, **answer}
            if patched != answer and _validate(patched, schema) is None:
                ctx.log_model(node, 0, 0, 0, 0, "filled_missing")
                log.warning("%s: model left out %s twice; filled in, the validator checks still run",
                            node, ", ".join(sorted(set(patched) - set(answer))))
                return patched
        if json_retry_done:
            ctx.log_model(node, 0, 0, 0, 0, "invalid_json")
            raise ModelError(f"{node}: the answer did not match the expected format ({problem})")
        json_retry_done = True
        payload = {**base_payload, "previous_response_id": body.get("id"),
                   "input": [{"role": "user", "content": f"Your answer was rejected: {problem}. "
                                                         "Answer again with valid JSON matching the schema only."}]}
    raise ModelError(f"{node}: too many tool rounds")


def _note(ctx, node: str, outcome: str) -> None:
    if hasattr(ctx, "log_model"):
        ctx.log_model(node, 0, 0, 0, 0, outcome)


def run_checked(ctx, node: str, check: Callable[[Any], list[str]], runner: Callable | None = None,
                **kw) -> tuple[Any, list[str]]:
    """A model task whose answer is checked by validator code. If the check finds problems, the model is shown
    them and asked once to correct its answer (it checks and repairs its own work). Returns (answer, problems
    still left); the caller sends whatever is left to a person. runner: run_model (tests pass a fake)."""
    runner = runner or run_model
    answer = runner(ctx, node, **kw)
    problems = check(answer)
    if not problems:
        return answer, []
    _note(ctx, node, "self_check_failed")
    retry_input = kw["user_input"] if isinstance(kw["user_input"], str) else json.dumps(kw["user_input"], default=str)
    retry = {**kw, "user_input": retry_input + "\n\nYOUR PREVIOUS ANSWER FAILED THESE CHECKS. Use the tools, fix every "
             "point and answer again in full:\n- " + "\n- ".join(problems[:30]) + "\n\nYour previous answer was:\n"
             + json.dumps(answer, default=str, ensure_ascii=False)[:12000]}
    try:
        answer2 = runner(ctx, node, **retry)
    except ModelError:
        return answer, problems
    problems2 = check(answer2)
    _note(ctx, node, "self_check_fixed" if not problems2 else "self_check_failed_again")
    return answer2, problems2


def execute_tool(by_name: dict, name: str, arguments: str | dict | None) -> tuple[dict, str]:
    """Run one tool safely. Returns (result, outcome). Errors go back to the model as data."""
    tool = by_name.get(name)
    if tool is None:
        return {"error": f"unknown tool {name}"}, "refused"
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
        if not isinstance(args, dict):
            raise ValueError("arguments must be an object")
        return {"result": tool.fn(**args)}, "ok"
    except Exception as exc:  # the model sees the error and can correct its call
        return {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}, "error"


# ---------------------------------------------------------------- Document Intelligence

def analyze(ctx, model_id: str, data: bytes, content_type: str, sha256: str, pages: str | None = None,
            timeout_s: int = 180) -> dict:
    """Run a prebuilt model (read / layout / invoice / receipt). Cached by file hash + model + pages."""
    cache_name = f"{sha256}/{model_id}{'-p' + pages.replace(',', '_') if pages else ''}.json"
    cached = ctx.cache_get("di-cache", cache_name)
    if cached is not None:
        result = json.loads(cached)
        ctx.log_tool("di_analyze", "di_analyze", {"model": model_id, "pages": pages, "cached": True},
                     {"pages": len(result.get("pages", []))}, 0, "ok")
        return result
    headers = docint_headers(ctx.client_id)
    params = {"api-version": DOCINT_API_VERSION}
    if pages:
        params["pages"] = pages
    url = f"{ctx.settings.docint_endpoint.rstrip('/')}/documentintelligence/documentModels/{model_id}:analyze"
    started = time.perf_counter()
    resp = with_retries(lambda: _post(url, params=params, headers={**headers, "Content-Type": content_type},
                                      data=data, timeout=60), f"Document Intelligence {model_id}")
    op_url = resp.headers["Operation-Location"]
    deadline = time.monotonic() + timeout_s
    result = None
    while time.monotonic() < deadline:
        _sleep(1.5)
        poll = with_retries(lambda: _get(op_url, headers=headers, timeout=30), "Document Intelligence poll")
        body = poll.json()
        status = body.get("status")
        if status == "succeeded":
            result = body.get("analyzeResult", {})
            break
        if status == "failed":
            raise ModelError(f"Document Intelligence {model_id} failed: {body.get('error', {}).get('code', 'unknown')}")
    if result is None:
        raise ModelError("Document Intelligence did not finish in time")
    n_pages = len(result.get("pages", [])) or 1
    cost = di_cost_inr(model_id, n_pages)
    ctx.add_di(n_pages, cost)
    ctx.log_tool("di_analyze", "di_analyze", {"model": model_id, "pages": pages}, {"pages": n_pages},
                 round((time.perf_counter() - started) * 1000), "ok", cost)
    ctx.cache_put("di-cache", cache_name, json.dumps(result, ensure_ascii=False))
    return result


def analyze_read(endpoint: str, pdf: bytes, client_id: str | None = None, timeout_s: int = 120) -> dict:
    """Used by the deployment proof: prebuilt-read on one PDF → {'pages': n, 'chars': n}."""
    headers = docint_headers(client_id)
    url = f"{endpoint.rstrip('/')}/documentintelligence/documentModels/prebuilt-read:analyze"
    resp = with_retries(lambda: _post(url, params={"api-version": DOCINT_API_VERSION},
                                      headers={**headers, "Content-Type": "application/pdf"}, data=pdf, timeout=60),
                        "Document Intelligence")
    op_url = resp.headers["Operation-Location"]
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        _sleep(2)
        body = with_retries(lambda: _get(op_url, headers=headers, timeout=30), "poll").json()
        if body.get("status") == "succeeded":
            result = body.get("analyzeResult", {})
            return {"pages": len(result.get("pages", [])), "chars": len(result.get("content", ""))}
        if body.get("status") == "failed":
            raise RuntimeError(f"analysis failed: {body.get('error', {}).get('code', 'unknown')}")
    raise TimeoutError("Document Intelligence did not finish in time")


def model_cost(settings, t_in: int, t_cached: int, t_out: int) -> Decimal:
    return call_cost_inr(settings.model_deployment, t_in, t_cached, t_out)
