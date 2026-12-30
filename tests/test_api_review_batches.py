"""Review (CONTRACT §2) and payment-run (CONTRACT §4) routes: roles, hand-off to books, bank-file checks.
The books layer is replaced by FakeBooks; its SQL is checked separately in test_books_sql.py."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi.testclient")
pytest.importorskip("jwt")
pytest.importorskip("bcrypt")

ROOT = Path(__file__).resolve().parents[1]
STRONG = "correct horse battery 42"
PATHS = (ROOT / "services" / "api", ROOT / "services" / "common", ROOT / "tests", ROOT / "tools")


class FakeBooks:
    def __init__(self):
        self.calls: list[tuple] = []
        self.version = {"batch_version_id": 7, "batch_code": "B-2026-W51", "version_no": 1, "status": "submitted",
                        "bank_file_path": "outputs/payments/B-2026-W51/v1/bank.csv",
                        "approval_pack_path": "outputs/payments/B-2026-W51/v1/approval_pack.pdf",
                        "recon_report_path": None, "soa_folder_path": None, "lines": []}
        self.refuse: Exception | None = None

    def _check(self):
        if self.refuse:
            raise self.refuse

    def open_items(self, limit):
        return [{"review_id": 1, "flag_code": "TOTAL_MISMATCH"}]

    def item(self, rid):
        return {"review_id": rid} if rid == 1 else None

    def resolve(self, rid, uid, action, note, fields, sid):
        self._check()
        self.calls.append(("resolve", rid, uid, action))
        return {"item": {"review_id": rid, "status": "resolved"}, "requeue_file_id": 3 if action == "retry" else None}

    def requeue(self, file_id):
        return {"file_id": file_id, "file_code": "F-3", "outlet_id": "outlet-01", "blob_path": "outlet-01/x.pdf",
                "sha256": "a" * 64}

    def document_detail(self, code):
        return {"document_code": code} if code == "D-1" else None

    def file_by_code(self, code):
        if code != "F-1":
            return None
        return {"file_code": "F-1", "outlet_id": "outlet-01", "blob_path": "outlet-01/a.pdf", "mime_type": "application/pdf"}

    def suppliers(self):
        return [{"supplier_id": "SUP-001", "name_en": "Fresh Farms"}]

    def hold(self, iid, uid, reason):
        self._check()
        self.calls.append(("hold", iid, uid))

    def release(self, iid, uid):
        self.calls.append(("release", iid, uid))

    def current_batch(self):
        return dict(self.version)

    def batch(self, vid):
        return dict(self.version) if vid == 7 else None

    def live_batch(self):
        return self.version if self.version["status"] not in ("rejected", "invalidated", "closed") else None

    def approve(self, vid, uid, sha):
        self._check()
        self.calls.append(("approve", vid, uid, sha))
        return "partly_approved"

    def reject(self, vid, uid, reason):
        self.calls.append(("reject", vid, uid))

    def record_download(self, vid, uid, sha):
        self._check()
        self.calls.append(("download", vid, uid, sha))

    def mark_paid(self, vid, uid, ref, value_date, lines):
        self.calls.append(("mark_paid", vid, uid, ref, len(lines)))


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setenv("UC3_AUTH_MODE", "keys")
    monkeypatch.setenv("JWT_SIGNING_KEY", "k" * 64)
    for p in PATHS:
        sys.path.insert(0, str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)
    main = importlib.import_module("app.main")
    from app import db, db_review, security, storage
    from fakes import FakeRepo, FakeStore
    from fastapi.testclient import TestClient

    security.signing_key.cache_clear()
    repo, store, books = FakeRepo(), FakeStore(), FakeBooks()
    main.app.dependency_overrides[db.get_repo] = lambda: repo
    main.app.dependency_overrides[storage.get_store] = lambda: store
    main.app.dependency_overrides[db_review.get_books] = lambda: books
    client = TestClient(main.app)
    tokens = {}
    for uid, email in ((1, "staff.outlet01@uc3-demo.test"), (2, "staff.outlet02@uc3-demo.test"),
                       (3, "accountant.a@uc3-demo.test"), (4, "owner@uc3-demo.test"), (5, "admin@uc3-demo.test")):
        repo.set_password(uid, security.hash_password(STRONG))
        r = client.post("/auth/login", json={"email": email, "password": STRONG})
        tokens[email.split("@")[0].split(".")[0] + ("2" if uid == 2 else "")] = {"Authorization": f"Bearer {r.json()['token']}"}
    yield client, repo, store, books, tokens
    main.app.dependency_overrides.clear()
    for p in PATHS:
        sys.path.remove(str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)


def test_review_roles(api):
    client, _, _, books, t = api
    assert client.get("/review/items", headers=t["staff"]).status_code == 403
    assert client.get("/review/items", headers=t["admin"]).status_code == 403
    assert client.get("/review/items", headers=t["owner"]).status_code == 200
    assert client.get("/review/items", headers=t["accountant"]).json()[0]["flag_code"] == "TOTAL_MISMATCH"
    assert client.get("/review/items/2", headers=t["accountant"]).status_code == 404
    # accountants resolve; only the owner confirms bank details
    assert client.post("/review/items/1/resolve", headers=t["owner"], json={"action": "accept"}).status_code == 403
    assert client.post("/review/items/1/resolve", headers=t["accountant"],
                       json={"action": "confirm_bank_details"}).status_code == 403
    assert client.post("/review/items/1/resolve", headers=t["owner"],
                       json={"action": "confirm_bank_details"}).status_code == 200
    books.calls.clear()
    r = client.post("/review/items/1/resolve", headers=t["accountant"], json={"action": "accept", "note": "ok"})
    assert r.status_code == 200 and books.calls == [("resolve", 1, 3, "accept")]


def test_retry_puts_the_file_back_on_the_queue(api):
    client, _, store, _, t = api
    client.post("/review/items/1/resolve", headers=t["accountant"], json={"action": "retry"})
    assert [m["eventType"] for m in store.messages] == ["uc3.FileReceived"]
    assert store.messages[0]["uc3"]["file_id"] == 3


def test_refused_moves_are_409(api):
    client, _, _, books, t = api
    from uc3common.books.base import Refused

    books.refuse = Refused("duplicate_number")
    r = client.post("/review/items/1/resolve", headers=t["accountant"], json={"action": "accept"})
    assert r.status_code == 409 and "duplicate_number" in r.json()["detail"]


def test_file_content_streams_and_checks_outlet(api):
    client, _, store, _, t = api
    store.blobs["outlet-01/a.pdf"] = (b"%PDF-1.7 x", "application/pdf", {})
    r = client.get("/files/F-1/content", headers=t["accountant"])
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and r.headers["content-type"] == "application/pdf"
    assert client.get("/files/F-1/content", headers=t["staff"]).status_code == 200
    assert client.get("/files/F-1/content", headers=t["staff2"]).status_code == 403
    assert client.get("/files/F-9/content", headers=t["accountant"]).status_code == 404


def test_documents_suppliers_hold(api):
    client, _, _, books, t = api
    assert client.get("/documents/D-1", headers=t["accountant"]).json() == {"document_code": "D-1"}
    assert client.get("/documents/D-2", headers=t["accountant"]).status_code == 404
    assert client.get("/suppliers", headers=t["staff"]).status_code == 403
    assert client.get("/suppliers", headers=t["accountant"]).json()[0]["supplier_id"] == "SUP-001"
    assert client.post("/invoices/5/hold", headers=t["accountant"], json={"reason": "no"}).status_code == 422
    assert client.post("/invoices/5/hold", headers=t["accountant"], json={"reason": "waiting for credit note"}).status_code == 200
    assert client.post("/invoices/5/release", headers=t["accountant"]).status_code == 200
    assert [c[0] for c in books.calls] == ["hold", "release"]


def test_batch_roles_and_approval(api):
    client, _, _, books, t = api
    assert client.get("/batches/current", headers=t["staff"]).status_code == 403
    cur = client.get("/batches/current", headers=t["owner"]).json()
    assert cur["batch_code"] == "B-2026-W51" and {f["kind"] for f in cur["files"]} == {"approval_pack_pdf", "approval_pack_xlsx"}
    sha = "b" * 64
    assert client.post("/batches/7/approve", headers=t["owner"], json={"bank_file_sha256": sha}).status_code == 403
    assert client.post("/batches/7/approve", headers=t["accountant"], json={"bank_file_sha256": "xyz"}).status_code == 422
    r = client.post("/batches/7/approve", headers=t["accountant"], json={"bank_file_sha256": sha})
    assert r.json() == {"status": "partly_approved"}
    assert client.post("/batches/7/reject", headers=t["accountant"], json={"reason": "too short"}).status_code == 422
    assert client.post("/batches/7/reject", headers=t["accountant"],
                       json={"reason": "Supplier SUP-004 bank details look changed"}).status_code == 200


def test_bank_file_is_validated_and_hash_recomputed(api):
    client, _, store, books, t = api
    from uc3common import bankfile

    def iban(bban):  # a checksum-valid fictional UAE IBAN
        n = int("".join(str(int(c, 36)) for c in bban + "AE00"))
        return f"AE{98 - n % 97:02d}{bban}"

    pays = [{"name": "Fresh Farms Trading", "iban": iban("0331234567890123456"), "bic": "BOMLAEAD",
             "amount": "1050.00", "reference": "INV FF-1"}]
    text, digest = bankfile.write("B-2026-W51", 1, iban("0260001015555555501"), "2026-12-21", pays)
    assert bankfile.validate(text) == []
    store.outputs["payments/B-2026-W51/v1/bank.csv"] = text.encode()
    assert client.get("/batches/7/bank-file", headers=t["accountant"]).status_code == 403
    r = client.get("/batches/7/bank-file", headers=t["owner"])
    assert r.status_code == 200 and r.headers["x-bank-file-sha256"] == digest
    assert books.calls[-1] == ("download", 7, 4, digest)
    # a file changed after approval: the recomputed hash no longer matches, books refuses it
    store.outputs["payments/B-2026-W51/v1/bank.csv"] = text.replace("1050.00", "9050.00").encode()
    client.get("/batches/7/bank-file", headers=t["owner"])
    assert books.calls[-1][3] == "invalid"


def test_mark_paid_and_run_now(api):
    client, repo, store, books, t = api
    body = {"bank_reference": "BNK-123", "value_date": "2026-12-22",
            "lines": [{"batch_line_id": 1, "result": "succeeded"}, {"batch_line_id": 2, "result": "failed",
                                                                    "failure_reason": "account closed"}]}
    assert client.post("/batches/7/mark-paid", headers=t["accountant"], json=body).status_code == 403
    assert client.post("/batches/7/mark-paid", headers=t["owner"], json=body).status_code == 200
    assert books.calls[-1] == ("mark_paid", 7, 4, "BNK-123", 2)
    # a run is open → no new one
    assert client.post("/batches/run-now", headers=t["owner"]).status_code == 409
    books.version["status"] = "closed"
    assert client.post("/batches/run-now", headers=t["accountant"]).status_code == 403
    assert client.post("/batches/run-now", headers=t["owner"]).status_code == 200
    assert store.payment_messages == [{"trigger": "run_now", "requested_by": 4}]
