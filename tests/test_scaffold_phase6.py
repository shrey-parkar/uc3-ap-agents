"""The 0.6.0 scaffold: one package per job, route modules per owner, books package and its rules."""
from __future__ import annotations

import importlib
import inspect
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def paths():
    added = [str(ROOT / "services" / "common"), str(ROOT / "services" / "worker")]
    sys.path[:0] = added
    yield
    for p in added:
        sys.path.remove(p)


def test_status_machines_copy_is_identical():
    a = json.loads((ROOT / "data/master/status_machines.json").read_text(encoding="utf-8"))
    b = json.loads((ROOT / "services/common/uc3common/books/status_machines.json").read_text(encoding="utf-8"))
    assert a == b, "copy data/master/status_machines.json to services/common/uc3common/books/"


def test_move_checks(paths):
    from uc3common.books import base

    base.check_move("accounting.invoices.status", "open", "in_batch")
    base.check_move("workflow.batch_versions.status", "pending_approval", "approved")
    with pytest.raises(base.InvalidMove):
        base.check_move("accounting.invoices.status", "paid", "open")
    with pytest.raises(base.InvalidMove):
        base.check_move("workflow.batch_versions.status", "preparing", "approved")


def test_books_interfaces_exist(paths):
    expected = {
        "documents": ["start_processing", "finish_file", "add_document", "save_extraction", "set_document_status"],
        "invoices": ["book", "open_invoice", "fix_fields", "hold", "release"],
        "reviews": ["raise_item", "open_items", "resolve"],
        "batches": ["new_version", "add_lines", "submit", "needs_attention", "invalidate", "current"],
        "approvals": ["approve", "reject", "record_download", "mark_paid"],
        "payments": ["post_version"],
    }
    for module, names in expected.items():
        mod = importlib.import_module(f"uc3common.books.{module}")
        for name in names:
            fn = getattr(mod, name)
            assert inspect.signature(fn).parameters and list(inspect.signature(fn).parameters)[0] == "conn", (module, name)


def test_each_job_has_its_package(paths, monkeypatch):
    from uc3jobs import __main__ as entry

    called = []
    for pkg in ("invoice", "payment", "followup"):
        mod = importlib.import_module(f"uc3jobs.{pkg}")
        monkeypatch.setattr(mod, "run", lambda s, p=pkg: called.append(p) or 0)
    monkeypatch.setattr(entry, "setup", lambda job: None)
    for job in ("invoice-agent", "payment-agent", "followup"):
        assert entry.main([job]) == 0
    assert called == ["invoice", "payment", "followup"]


def test_api_route_modules_are_included():
    main = (ROOT / "services/api/app/main.py").read_text(encoding="utf-8")
    assert "include_router(review_router)" in main and "include_router(batches_router)" in main
