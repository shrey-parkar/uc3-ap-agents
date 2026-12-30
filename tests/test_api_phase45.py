"""Phase 4 (sign-in, users) and Phase 5 (uploads, intake gate) API tests. No Azure needed:
the database and storage are in-memory fakes with the same unique rules as the real tables."""
from __future__ import annotations

import csv
import importlib
import io
import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi.testclient")
pytest.importorskip("bcrypt")
pytest.importorskip("jwt")
pytest.importorskip("pypdf")

ROOT = Path(__file__).resolve().parents[1]
UPLOADS = ROOT / "data" / "generated" / "uploads"
MANIFEST = ROOT / "data" / "generated" / "manifest.csv"
STRONG = "correct horse battery 42"


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("UC3_AUTH_MODE", "keys")
    monkeypatch.setenv("JWT_SIGNING_KEY", "k" * 64)
    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    for p in (ROOT / "services" / "api", ROOT / "services" / "common", ROOT / "tests"):
        sys.path.insert(0, str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)
    main = importlib.import_module("app.main")
    from app import db, security, storage
    from fakes import FakeRepo, FakeStore
    from fastapi.testclient import TestClient

    security.signing_key.cache_clear()
    repo, store = FakeRepo(), FakeStore()
    main.app.dependency_overrides[db.get_repo] = lambda: repo
    main.app.dependency_overrides[storage.get_store] = lambda: store
    client = TestClient(main.app)
    yield client, repo, store, security
    main.app.dependency_overrides.clear()
    for p in (ROOT / "services" / "api", ROOT / "services" / "common", ROOT / "tests"):
        sys.path.remove(str(p))
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        sys.modules.pop(m)


def _activate(repo, security, user_id, password=STRONG):
    repo.set_password(user_id, security.hash_password(password))


def _login(client, email, password=STRONG):
    return client.post("/auth/login", json={"email": email, "password": password})


def _token(client, email):
    r = _login(client, email)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _pdf(text="Invoice FF-1 total AED 105.00", pages=1) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, invariant=1, pageCompression=0)
    for i in range(pages):
        c.drawString(72, 720, f"{text} page {i + 1} " + "x" * 40)
        for r in range(30):
            c.drawString(72, 690 - r * 18, f"line {r} detail detail detail {r * 3.5:.2f}")
        c.showPage()
    c.save()
    return buf.getvalue()


def _upload(client, headers, files, **form):
    return client.post("/uploads/files", headers=headers, data={k: v for k, v in form.items() if v},
                       files=[("files", (name, data, "application/octet-stream")) for name, data in files])


# ---------------------------------------------------------------- sign-in

def test_inactive_account_cannot_sign_in(env):
    client, repo, _, _ = env
    r = _login(client, "staff.outlet01@uc3-demo.test")
    assert r.status_code == 401 and "incorrect" in r.json()["detail"]
    assert repo.events[-1]["action"] == "login.failed"


def test_sign_in_and_me(env):
    client, repo, _, security = env
    _activate(repo, security, 1)
    r = _login(client, "STAFF.outlet01@uc3-demo.test ")  # case and spaces don't matter
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "staff" and body["user"]["outlet_id"] == "outlet-01"
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {body['token']}"}).json()
    assert me["email"] == "staff.outlet01@uc3-demo.test"
    assert any(e["action"] == "login.ok" for e in repo.events)


def test_unknown_user_gets_the_same_answer(env):
    client, repo, _, security = env
    _activate(repo, security, 1)
    unknown = _login(client, "nobody@uc3-demo.test")
    wrong = _login(client, "staff.outlet01@uc3-demo.test", "wrong password!!")
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


def test_lockout_after_five_failures_and_admin_unlock(env):
    client, repo, _, security = env
    _activate(repo, security, 1)
    _activate(repo, security, 5)
    for _ in range(5):
        assert _login(client, "staff.outlet01@uc3-demo.test", "wrong password!!").status_code == 401
    assert repo.users[1]["locked_until"] is not None
    assert _login(client, "staff.outlet01@uc3-demo.test").status_code == 401  # right password, still locked
    assert repo.events[-1]["action"] == "login.locked"
    admin = _token(client, "admin@uc3-demo.test")
    assert client.post("/admin/users/1/unlock", headers=admin).status_code == 200
    assert _login(client, "staff.outlet01@uc3-demo.test").status_code == 200


def test_tokens_are_checked(env):
    client, repo, _, security = env
    _activate(repo, security, 1)
    h = _token(client, "staff.outlet01@uc3-demo.test")
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": h["Authorization"][:-2] + "xx"}).status_code == 401
    import jwt

    forged = jwt.encode({"iss": "uc3-ap-api", "sub": "5", "role": "admin", "iat": 1, "exp": 4102444800}, "other-key-" * 6,
                        algorithm="HS256")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    repo.users[1]["is_active"] = False  # deactivation works at once, not at token expiry
    assert client.get("/auth/me", headers=h).status_code == 401


def test_roles(env):
    client, repo, _, security = env
    for uid in (1, 3, 5):
        _activate(repo, security, uid)
    staff, acc, admin = (_token(client, e) for e in
                         ("staff.outlet01@uc3-demo.test", "accountant.a@uc3-demo.test", "admin@uc3-demo.test"))
    assert client.get("/admin/users", headers=staff).status_code == 403
    assert client.get("/admin/users", headers=acc).status_code == 403
    users = client.get("/admin/users", headers=admin).json()
    assert len(users) == 5 and "password_hash" not in users[0]
    assert _upload(client, acc, [("a.pdf", _pdf())]).status_code == 403  # accountants don't upload
    assert [o["outlet_id"] for o in client.get("/outlets", headers=staff).json()] == ["outlet-01"]
    assert len(client.get("/outlets", headers=acc).json()) == 6


def test_password_rules_and_change(env):
    client, repo, _, security = env
    _activate(repo, security, 5)
    admin = _token(client, "admin@uc3-demo.test")
    r = client.post("/admin/users/1/password", headers=admin, json={"password": "short"})
    assert r.status_code == 400
    assert client.post("/admin/users/1/password", headers=admin, json={"password": STRONG}).status_code == 200
    assert repo.users[1]["is_active"]
    staff = _token(client, "staff.outlet01@uc3-demo.test")
    bad = client.post("/auth/password", headers=staff, json={"current_password": "nope", "new_password": "x" * 14})
    assert bad.status_code == 400
    ok = client.post("/auth/password", headers=staff, json={"current_password": STRONG, "new_password": "a new long password"})
    assert ok.status_code == 200
    assert _login(client, "staff.outlet01@uc3-demo.test", "a new long password").status_code == 200
    assert client.post("/admin/users/5/active", headers=admin, json={"active": False}).status_code == 400  # not yourself


# ---------------------------------------------------------------- uploads

@pytest.fixture()
def staff(env):
    client, repo, store, security = env
    for uid in (1, 2, 5):
        _activate(repo, security, uid)
    return (client, repo, store, _token(client, "staff.outlet01@uc3-demo.test"),
            _token(client, "staff.outlet02@uc3-demo.test"), _token(client, "admin@uc3-demo.test"))


def test_accepted_file_is_stored_once_and_queued(staff):
    client, repo, store, s1, _, _ = staff
    data = _pdf()
    r = _upload(client, s1, [("Fresh Farms FF-1.pdf", data)])
    assert r.status_code == 200
    body = r.json()
    code = body["upload_code"]
    assert code.startswith("UPL-") and len(code) == 19 and body["outlet_id"] == "outlet-01"
    res = body["results"][0]
    assert res["result"] == "accepted" and res["pages"] == 1
    f = repo.files[0]
    assert f["processing_status"] == "queued" and f["gate_status"] == "accepted"
    assert f["blob_path"].startswith(f"outlet-01/") and f["blob_path"].endswith(f"/{code}/F-000001.pdf")
    stored, ctype, meta = store.blobs[f["blob_path"]]
    assert stored == data and ctype == "application/pdf" and meta["original_name"] == "Fresh%20Farms%20FF-1.pdf"
    assert store.messages[0]["eventType"] == "uc3.FileReceived"
    assert store.messages[0]["uc3"]["file_code"] == "F-000001"
    assert repo.events[-1]["action"] == "upload.batch"


def test_same_outlet_duplicate_and_cross_outlet_copy(staff):
    client, repo, store, s1, s2, _ = staff
    data = _pdf()
    first = _upload(client, s1, [("a.pdf", data), ("a (1).pdf", data)]).json()["results"]
    assert [r["result"] for r in first] == ["accepted", "already_uploaded"]
    assert first[1]["duplicate_of"] == "F-000001"
    again = _upload(client, s1, [("a.pdf", data)]).json()["results"][0]
    assert again["result"] == "already_uploaded"
    other = _upload(client, s2, [("a.pdf", data)]).json()["results"][0]
    assert other["result"] == "cross_outlet_copy" and other["original_outlet"] == "outlet-01"
    copy_row = repo.files[-1]
    assert copy_row["blob_path"] is None and copy_row["processing_status"] == "not_applicable"
    assert store.messages[-1]["eventType"] == "uc3.CrossOutletCopy"
    assert len(store.blobs) == 1  # one blob for one original, whatever happens
    twice = _upload(client, s2, [("a.pdf", data)]).json()["results"][0]
    assert twice["result"] == "already_uploaded"


def test_original_still_receiving_asks_to_retry(staff):
    client, repo, store, s1, s2, _ = staff
    data = _pdf()
    repo.insert_file(upload_code="UPL-20261216-AAAAAA", outlet_id="outlet-01", uploaded_by=1, original_name="a.pdf",
                     size_bytes=len(data), sha256=__import__("hashlib").sha256(data).hexdigest(),
                     gate_status="accepted", processing_status="receiving")
    r = _upload(client, s2, [("a.pdf", data)]).json()["results"][0]
    assert r["result"] == "retry"
    assert len(repo.files) == 1


def test_claim_race_is_resolved_by_the_unique_rule(staff, monkeypatch):
    client, repo, store, s1, _, _ = staff
    data = _pdf()
    real_insert = repo.insert_file
    state = {"raced": False}

    def racing_insert(**f):
        if f["gate_status"] == "accepted" and not state["raced"]:
            state["raced"] = True  # outlet-02 claims the same file between our check and our insert
            real_insert(**{**f, "outlet_id": "outlet-02", "uploaded_by": 2, "processing_status": "queued"})
        return real_insert(**f)

    monkeypatch.setattr(repo, "insert_file", racing_insert)
    r = _upload(client, s1, [("a.pdf", data)]).json()["results"][0]
    assert r["result"] == "cross_outlet_copy"
    assert sum(f["gate_status"] == "accepted" for f in repo.files) == 1


def test_storage_failure_releases_the_claim(staff):
    client, repo, store, s1, _, _ = staff
    data = _pdf()
    store.fail_blob = True
    assert _upload(client, s1, [("a.pdf", data)]).json()["results"][0]["result"] == "failed"
    assert repo.files[0]["processing_status"] == "upload_failed"
    store.fail_blob = False
    assert _upload(client, s1, [("a.pdf", data)]).json()["results"][0]["result"] == "accepted"


def test_api_always_sends_the_queue_messages(staff):
    """No Event Grid (20 Dec 2026): the API sends one message per accepted file and per cross-outlet copy."""
    client, repo, store, s1, s2, _ = staff
    data = _pdf()
    _upload(client, s1, [("a.pdf", data)])
    _upload(client, s2, [("a.pdf", data)])
    assert [m["eventType"] for m in store.messages] == ["uc3.FileReceived", "uc3.CrossOutletCopy"]


def test_outlet_rules_and_upload_code_ownership(staff):
    client, repo, store, s1, s2, admin = staff
    assert _upload(client, s1, [("a.pdf", _pdf())], outlet_id="outlet-02").status_code == 403
    assert _upload(client, admin, [("a.pdf", _pdf())]).status_code == 400  # admin must choose an outlet
    r = _upload(client, admin, [("a.pdf", _pdf("admin"))], outlet_id="outlet-03")
    assert r.status_code == 200 and r.json()["outlet_id"] == "outlet-03"
    code = _upload(client, s1, [("b.pdf", _pdf("b"))]).json()["upload_code"]
    assert _upload(client, s2, [("c.pdf", _pdf("c"))], upload_code=code).status_code == 403
    assert _upload(client, s1, [("c.pdf", _pdf("c"))], upload_code="UPL-bad").status_code == 400
    assert _upload(client, s1, [(f"{i}.pdf", b"x") for i in range(21)]).status_code == 413


def test_upload_limit_counts_across_batches(staff):
    client, repo, store, s1, _, _ = staff
    repo._settings["max_upload_files"] = "2"
    code = _upload(client, s1, [("a.pdf", _pdf("a")), ("b.pdf", _pdf("b"))]).json()["upload_code"]
    third = _upload(client, s1, [("c.pdf", _pdf("c"))], upload_code=code).json()["results"][0]
    assert third["result"] == "rejected" and third["reason"] == "upload_limit"


def test_recent_files_by_role(staff):
    client, repo, store, s1, s2, admin = staff
    _upload(client, s1, [("a.pdf", _pdf("a"))])
    _upload(client, s2, [("b.pdf", _pdf("b"))])
    assert {f["outlet_id"] for f in client.get("/uploads/files", headers=s1).json()} == {"outlet-01"}
    assert len(client.get("/uploads/files", headers=admin).json()) == 2
    assert len(client.get("/uploads/files?outlet_id=outlet-02", headers=admin).json()) == 1


@pytest.mark.skipif(not UPLOADS.exists(), reason="generated uploads not built (python tools/gen/build.py)")
def test_all_generated_documents_through_the_api(staff):
    """All 265 generated files, uploaded per outlet: every gate result matches the manifest."""
    client, repo, store, _, _, admin = staff
    rows = list(csv.DictReader(MANIFEST.open(encoding="utf-8")))
    by_outlet: dict[str, list[dict]] = {}
    for r in rows:
        by_outlet.setdefault(r["outlet"], []).append(r)
    got = {}
    for outlet, items in sorted(by_outlet.items()):
        items.sort(key=lambda r: r["file"])
        code = None
        for i in range(0, len(items), 10):
            batch = items[i:i + 10]
            body = _upload(client, admin, [(r["file"].split("/", 1)[1], (UPLOADS / r["file"]).read_bytes()) for r in batch],
                           outlet_id=outlet, upload_code=code).json()
            code = body["upload_code"]
            for r, res in zip(batch, body["results"]):
                got[r["file"]] = res
    for r in rows:
        res = got[r["file"]]
        if r["intake"] in ("rejected", "ignored"):
            assert (res["result"], res["reason"]) == ("rejected", r["intake_reason"]), r["file"]
        elif r["intake"] == "duplicate":
            assert res["result"] in ("already_uploaded", "accepted"), r["file"]
        else:
            assert res["result"] in ("accepted", "cross_outlet_copy", "already_uploaded"), (r["file"], res)
    results = [g["result"] for g in got.values()]
    assert results.count("already_uploaded") == 1          # the "(1)" copy inside outlet-05's upload
    assert results.count("cross_outlet_copy") == 2         # two files sent to a second outlet
    assert results.count("rejected") == 12                 # 10 rejected + 2 ignored system files
    heic = next(f for f in repo.files if f["original_name"] == "IMG_3089.heic")
    assert heic["converted_from"] == "heic" and heic["blob_path"].endswith(".jpg")
    assert len(store.blobs) == results.count("accepted") == 250
