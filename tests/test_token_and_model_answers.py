"""Fixes from the first live run (21 Dec 2026): tokens are reused, and a model answer that leaves out its own
working twice no longer fails the whole file."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in ("services/common", "services/worker"):
    sys.path.insert(0, str(ROOT / p))

from uc3common import identity  # noqa: E402
from uc3jobs import ai  # noqa: E402
from uc3jobs.invoice import prompts  # noqa: E402


def test_token_is_reused_until_close_to_expiry(monkeypatch):
    calls = []

    class Cred:
        def get_token(self, scope):
            calls.append(scope)
            return SimpleNamespace(token=f"t{len(calls)}", expires_on=time.time() + 3600)

    identity._TOKENS.clear()
    monkeypatch.setattr(identity, "credential", lambda cid=None: Cred())
    assert identity.bearer(identity.SCOPE_SQL) == "t1"
    assert identity.bearer(identity.SCOPE_SQL) == "t1"
    assert len(calls) == 1
    # a token within 5 minutes of expiry is renewed
    identity._TOKENS[(identity.SCOPE_SQL, None)] = ("old", time.time() + 60)
    assert identity.bearer(identity.SCOPE_SQL) == "t2"
    identity._TOKENS.clear()


class Ctx:
    def __init__(self):
        self.settings = SimpleNamespace(model_deployment="gpt-5-mini")
        self.client_id = None
        self.logged = []

    def check_budget(self):
        pass

    def log_model(self, node, *a):
        self.logged.append(a[-1])


def _reply(obj):
    return {"id": "r", "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(obj)}]}],
            "usage": {"input_tokens": 1, "output_tokens": 1}}


def test_missing_working_twice_is_filled_not_fatal(monkeypatch):
    schema = prompts.extract_answer_schema()
    answer = {"extraction": {}, "suspicious_text": None}          # no `working`
    monkeypatch.setattr(ai, "_responses", lambda *a, **k: (_reply(answer), 5))
    monkeypatch.setattr(ai, "_validate", lambda ans, sch: None if "working" in ans else "'working' is a required property")
    ctx = Ctx()
    out = ai.run_model(ctx, "analyse_and_extract", instructions="x", user_input="y", schema=schema,
                       fill_if_missing=prompts.EXTRACT_FILL_IF_MISSING)
    assert out["working"]["computed_total"] is None and "filled_missing" in ctx.logged
    with pytest.raises(ai.ModelError):                            # without the fill it still fails, as before
        ai.run_model(Ctx(), "analyse_and_extract", instructions="x", user_input="y", schema=schema)


def test_validator_ignores_empty_working():
    from decimal import Decimal

    from uc3jobs.invoice import validate

    ext = {"lines": [{"amount": "100.00", "vat_rate": "0.05"}], "subtotal": "100.00", "vat_amount": "5.00", "total": "105.00"}
    flags, checks = validate.check_amounts(ext, prompts.EXTRACT_FILL_IF_MISSING["working"], Decimal("0.05"), Decimal("0.05"))
    assert not [f for f in flags if f.code == "VALIDATOR_DISAGREES"]
