"""Everything one agent run needs: settings, the SQL connection, the run row, Blob access, cost totals.

Logging rules: every model round and every tool call becomes one agent.agent_calls row; arguments and
results are shortened and never contain secrets or whole documents.
"""
from __future__ import annotations

import json
import time
from decimal import Decimal

from . import audit
from .ai import Usage, execute_tool, model_cost

MAX_LOG_CHARS = 4000


def _short(value) -> dict | None:
    if value is None:
        return None
    text = json.dumps(value, default=str, ensure_ascii=False)
    if len(text) <= MAX_LOG_CHARS:
        return value if isinstance(value, dict) else {"value": value}
    return {"truncated": text[:MAX_LOG_CHARS]}


class BlobStore:
    """Blob containers documents / outputs / archive / di-cache (storage key or identity: uc3common.auth)."""

    def __init__(self, settings, client_id: str | None = None) -> None:
        from azure.storage.blob import BlobServiceClient
        from uc3common.auth import storage_credential

        self.svc = BlobServiceClient(settings.blob_url, credential=storage_credential(settings.storage_account, client_id))

    def get(self, container: str, path: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            return self.svc.get_container_client(container).download_blob(path).readall()
        except ResourceNotFoundError:
            return None

    def put(self, container: str, path: str, data: bytes, content_type: str = "application/octet-stream",
            overwrite: bool = True) -> str:
        from azure.storage.blob import ContentSettings

        self.svc.get_container_client(container).upload_blob(
            path, data, overwrite=overwrite, content_settings=ContentSettings(content_type=content_type))
        return f"{container}/{path}"

    def list(self, container: str, prefix: str) -> list[str]:
        return [b.name for b in self.svc.get_container_client(container).list_blobs(name_starts_with=prefix)]

    def copy_prefix(self, src_container: str, prefix: str, dst_container: str, dst_prefix: str) -> int:
        n = 0
        for name in self.list(src_container, prefix):
            data = self.get(src_container, name)
            if data is not None:
                self.put(dst_container, dst_prefix + name[len(prefix):], data)
                n += 1
        return n


class RunContext:
    def __init__(self, settings, conn, run_id: int, agent: str, blob=None, client_id: str | None = None) -> None:
        self.settings = settings
        self.conn = conn
        self.run_id = run_id
        self.agent = agent
        self.blob = blob
        self.client_id = client_id
        self.usage = Usage()

    # ---- cost (recorded per run; there is no daily cap)
    def add_di(self, pages: int, cost: Decimal) -> None:
        self.usage.di_pages += pages
        self.usage.cost_inr += cost

    # ---- logging
    def log_model(self, node: str, t_in: int, t_cached: int, t_out: int, ms: int, outcome: str) -> None:
        cost = model_cost(self.settings, t_in, t_cached, t_out) if (t_in or t_out) else Decimal("0")
        self.usage.tokens_in += t_in
        self.usage.tokens_out += t_out
        self.usage.cost_inr += cost
        audit.model_call(self.conn, self.run_id, node, self.settings.model_deployment, t_in, t_cached, t_out,
                         cost, ms, outcome, role="worker")

    def log_tool(self, node: str, tool: str, args, result, ms: int, outcome: str = "ok",
                 cost: Decimal = Decimal("0")) -> None:
        audit.tool_call(self.conn, self.run_id, node, tool, _short(args), _short(result), ms, outcome, cost)

    def run_tool(self, node: str, by_name: dict, name: str, arguments):
        started = time.perf_counter()
        result, outcome = execute_tool(by_name, name, arguments)
        try:
            args = json.loads(arguments) if isinstance(arguments, str) else arguments
        except json.JSONDecodeError:
            args = {"raw": str(arguments)[:200]}
        self.log_tool(node, name or "unknown", args, result, round((time.perf_counter() - started) * 1000), outcome)
        return result

    def checkpoint(self, step: str, state: dict) -> None:
        audit.checkpoint(self.conn, self.run_id, step, state)

    # ---- blob helpers
    def cache_get(self, container: str, path: str) -> str | None:
        if self.blob is None:
            return None
        data = self.blob.get(container, path)
        return None if data is None else data.decode("utf-8")

    def cache_put(self, container: str, path: str, text: str) -> None:
        if self.blob is not None:
            self.blob.put(container, path, text.encode("utf-8"), "application/json")

    def finish(self, status: str, error: str | None = None) -> None:
        u = self.usage
        audit.finish_run(self.conn, self.run_id, status, u.tokens_in, u.tokens_out, u.cost_inr, u.di_pages, error)


class Buffered:
    """Stands in for the RunContext inside a worker thread: model, tool and Document Intelligence logging is
    kept in memory and written to the database afterwards by the main thread (one SQL connection is never used
    from two threads). The blob cache is shared: blob clients are safe to use from several threads."""

    def __init__(self, ctx) -> None:
        self._ctx = ctx
        self.settings = getattr(ctx, "settings", None)
        self.client_id = getattr(ctx, "client_id", None)
        self.calls: list[tuple[str, tuple]] = []

    def log_model(self, *a) -> None:
        self.calls.append(("log_model", a))

    def log_tool(self, *a, **kw) -> None:
        self.calls.append(("log_tool", a + tuple(kw.values())))

    def add_di(self, *a) -> None:
        self.calls.append(("add_di", a))

    def cache_get(self, container: str, path: str):
        fn = getattr(self._ctx, "cache_get", None)
        return fn(container, path) if fn else None

    def cache_put(self, container: str, path: str, text: str) -> None:
        fn = getattr(self._ctx, "cache_put", None)
        if fn:
            fn(container, path, text)

    def run_tool(self, node, by_name, name, arguments):
        started = time.perf_counter()
        result, outcome = execute_tool(by_name, name, arguments)
        try:
            args = json.loads(arguments) if isinstance(arguments, str) else arguments
        except json.JSONDecodeError:
            args = {"raw": str(arguments)[:200]}
        self.log_tool(node, name or "unknown", args, result, round((time.perf_counter() - started) * 1000), outcome)
        return result

    def replay(self, ctx) -> None:
        for name, a in self.calls:
            fn = getattr(ctx, name, None)
            if fn is not None:
                fn(*a)
