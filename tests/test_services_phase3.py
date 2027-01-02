"""Unit tests for the Phase 3 service code (no Azure needed)."""
from __future__ import annotations

import base64
import importlib
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

pytest.importorskip("azure.identity", reason="service dependencies not installed (pip install -r requirements-dev.txt)")

ROOT = Path(__file__).resolve().parents[1]
for sub in ("services/common", "services/worker"):
    sys.path.insert(0, str(ROOT / sub))

from uc3common.pricing import call_cost_inr  # noqa: E402
from uc3common.settings import Settings  # noqa: E402
from uc3common.sql import token_struct  # noqa: E402
from uc3jobs.ai import parse_responses_output  # noqa: E402
from uc3jobs.email import NotAllowed, check_allowed  # noqa: E402
from uc3jobs.events import parse_blob_created  # noqa: E402

EVENT = {
    "id": "e-1",
    "eventType": "uc3.FileReceived",  # sent by ap-api (no Event Grid since 20 Dec 2026)
    "data": {"url": "https://uc3apstabc123.blob.core.windows.net/documents/MAR/2026-12/UPL-000041/D-000312.pdf"},
}


def test_event_plain_json():
    blob = parse_blob_created(json.dumps(EVENT))
    assert blob.container == "documents"
    assert blob.blob_path == "MAR/2026-12/UPL-000041/D-000312.pdf"
    assert blob.event_id == "e-1"


def test_event_base64_and_array():
    encoded = base64.b64encode(json.dumps([EVENT]).encode()).decode()
    assert parse_blob_created(encoded).blob_path.endswith("D-000312.pdf")


def test_event_url_encoded_name():
    e = dict(EVENT, data={"url": "https://x.blob.core.windows.net/documents/MAR/2026-12/UPL-1/D%20000.pdf"})
    assert parse_blob_created(json.dumps(e)).blob_path == "MAR/2026-12/UPL-1/D 000.pdf"


@pytest.mark.parametrize("bad", ["not json", json.dumps({"eventType": "Microsoft.Storage.BlobDeleted"}),
                                 json.dumps({"eventType": "Microsoft.Storage.BlobCreated", "data": {"url": "https://x/documents/a.pdf"}}),
                                 json.dumps({"eventType": "uc3.FileReceived", "data": {}})])
def test_event_rejects_bad_messages(bad):
    with pytest.raises(ValueError):
        parse_blob_created(bad)


def test_pricing_worker_and_cached_tokens():
    # 1M fresh input at $0.25 = $0.25 = ₹23.75
    assert call_cost_inr("gpt-5-mini", 1_000_000, 0, 0) == Decimal("23.7500")
    # cached tokens cost a tenth
    assert call_cost_inr("gpt-5-mini", 1_000_000, 1_000_000, 0) == Decimal("2.3750")
    # one model only since 20 Dec 2026
    with pytest.raises(KeyError):
        call_cost_inr("gpt-5.4-mini", 0, 0, 1_000_000)


def test_pricing_unknown_deployment():
    with pytest.raises(KeyError):
        call_cost_inr("gpt-5.4", 1, 0, 1)


def test_responses_parsing():
    body = {
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": "output_text", "text": "OK"}]},
        ],
        "usage": {"input_tokens": 12, "output_tokens": 70, "input_tokens_details": {"cached_tokens": 0}},
    }
    assert parse_responses_output(body) == ("OK", 12, 0, 70)


def test_email_allow_list():
    check_allowed(["A@x.com"], ["a@x.com"])
    with pytest.raises(NotAllowed):
        check_allowed(["a@x.com", "stranger@y.com"], ["a@x.com"])
    with pytest.raises(NotAllowed):
        check_allowed([], ["a@x.com"])


def test_settings_allow_list_parsing(monkeypatch):
    monkeypatch.setenv("EMAIL_ALLOW_LIST", " A@x.com; b@y.com ,c@z.com;; ")
    assert Settings().email_allow_list == ["a@x.com", "b@y.com", "c@z.com"]


def test_token_struct_layout():
    packed = token_struct("ab")
    assert packed[:4] == (4).to_bytes(4, "little") and packed[4:] == "ab".encode("utf-16-le")


@pytest.mark.parametrize("svc", ["api", "mock"])
def test_http_health_endpoints(svc, monkeypatch):
    fastapi_testclient = pytest.importorskip("fastapi.testclient")
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    sys.path.insert(0, str(ROOT / "services" / svc))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)
    try:
        module = importlib.import_module("app.main")
        client = fastapi_testclient.TestClient(module.app)
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/").json()["phase"] >= 3
    finally:
        sys.path.remove(str(ROOT / "services" / svc))
        for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
            sys.modules.pop(m)


def test_job_entrypoint_rejects_unknown_job(capsys):
    from uc3jobs.__main__ import main
    assert main(["delete-everything"]) == 2


def test_proof_sample_is_a_build_set_document():
    """The proof uses a training-split file, never one from the held-out test set. The sample is a copy
    of FreshFarms_FF-2665.pdf (outlet-01; its cross-outlet copy is in outlet-03). It is identified by
    name: regenerating the data with other library versions changes the bytes, not the split."""
    import csv
    sample = ROOT / "services/worker/uc3jobs/sample/sample_invoice.pdf"
    assert sample.exists() and sample.read_bytes()[:5] == b"%PDF-"
    with open(ROOT / "data/generated/manifest.csv", newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["file"].endswith("/FreshFarms_FF-2665.pdf")]
    assert rows and all(r["split"] == "build" for r in rows)


def test_event_from_ap_api():
    msg = {"id": "m-1", "eventType": "uc3.FileReceived",
           "data": {"url": "https://acct.blob.core.windows.net/documents/outlet-01/2026-12/UPL-20261216-ABCDEF/F-000001.pdf"},
           "uc3": {"file_code": "F-000001"}}
    blob = parse_blob_created(json.dumps(msg))
    assert blob.container == "documents" and blob.blob_path.endswith("F-000001.pdf")
    assert blob.event_type == "uc3.FileReceived" and blob.file_code == "F-000001"
