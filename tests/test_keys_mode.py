"""Keys mode (release 0.4.1): the switch, which app gets which key, request signing, no leaks."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "common"))
sys.path.insert(0, str(ROOT / "services" / "worker"))

from uc3common import auth  # noqa: E402

CA = (ROOT / "infra" / "modules" / "containerapps.bicep").read_text(encoding="utf-8")

# The plan in the docs and in the chat: which secrets each app or job receives.
EXPECTED_SECRETS = {
    "web": "secretAcr",
    "api": "concat(secretAcr, secretStorage, secretJwt)",
    "mockAcc": "secretAcr",
    "mockStock": "secretAcr",
    "jobInvoice": "concat(secretAcr, secretStorage, secretStorageConn, secretOpenAi, secretDocInt)",
    "jobPayment": "concat(secretAcr, secretStorage, secretOpenAi, secretAcs)",
    "jobFollowup": "concat(secretAcr, secretStorage, secretAcs)",
    "jobProof": "concat(secretAcr, secretStorage, secretOpenAi, secretDocInt, secretAcs)",
}


def _resource_block(name: str) -> str:
    start = CA.index(f"resource {name} ")
    nxt = CA.find("\nresource ", start + 1)
    return CA[start: nxt if nxt != -1 else len(CA)]


@pytest.mark.parametrize("res,expected", EXPECTED_SECRETS.items())
def test_each_app_gets_only_its_keys(res, expected):
    block = _resource_block(res)
    assert f"secrets: {expected}" in block


def test_web_and_mocks_get_no_service_key():
    for res in ("web", "mockAcc", "mockStock"):
        block = _resource_block(res)
        for env in ("STORAGE_ACCOUNT_KEY", "OPENAI_API_KEY", "DOCINT_KEY", "ACS_KEY", "JWT_SIGNING_KEY", "envStorage"):
            assert env not in block, (res, env)


def test_invoice_agent_cannot_send_email_and_payment_has_no_document_intelligence():
    assert "envAcs" not in _resource_block("jobInvoice") and "secretAcs" not in _resource_block("jobInvoice")
    assert "envDocInt" not in _resource_block("jobPayment")


def test_keys_are_only_read_in_keys_mode():
    for line in CA.splitlines():
        if re.search(r"listKeys\(\)|listCredentials\(\)", line) and "law.listKeys" not in line:
            assert line.lstrip().startswith(("var secret", "value:")), line
    for var in ("secretAcr", "secretStorage", "secretStorageConn", "secretOpenAi", "secretDocInt", "secretAcs", "secretJwt"):
        m = re.search(rf"var {var} = ([^\n]+)", CA)
        assert m and m.group(1).startswith("useKeys"), var


def test_no_key_in_outputs():
    outputs = [l for p in (ROOT / "infra").rglob("*.bicep") for l in p.read_text(encoding="utf-8").splitlines()
               if l.startswith("output ")]
    assert outputs
    assert not any(re.search(r"(?i)listKeys|listCredentials|jwt|secret|key\b", l) for l in outputs), outputs


def test_switch_in_config_and_params():
    assert re.search(r'^UC3_AUTH_MODE="(keys|identity)"', (ROOT / "infra" / "config.env").read_text(encoding="utf-8"), re.M)
    params = (ROOT / "infra" / "main.bicepparam").read_text(encoding="utf-8")
    assert "readEnvironmentVariable('UC3_AUTH_MODE', 'identity')" in params
    main = (ROOT / "infra" / "main.bicep").read_text(encoding="utf-8")
    assert "@secure()\nparam jwtSigningKey string" in main
    assert "adminUserEnabled: authMode == 'keys'" in main


def test_mode_defaults_and_validation(monkeypatch):
    monkeypatch.delenv("UC3_AUTH_MODE", raising=False)
    assert auth.mode() == "identity"
    monkeypatch.setenv("UC3_AUTH_MODE", "KEYS")
    assert auth.keys_mode()
    monkeypatch.setenv("UC3_AUTH_MODE", "password")
    with pytest.raises(ValueError):
        auth.mode()


def test_key_headers(monkeypatch):
    monkeypatch.setenv("UC3_AUTH_MODE", "keys")
    monkeypatch.setenv("OPENAI_API_KEY", "k-openai")
    monkeypatch.setenv("DOCINT_KEY", "k-docint")
    assert auth.openai_headers() == {"api-key": "k-openai"}
    assert auth.docint_headers() == {"Ocp-Apim-Subscription-Key": "k-docint"}


def test_missing_key_names_the_variable_not_a_value(monkeypatch):
    monkeypatch.setenv("UC3_AUTH_MODE", "keys")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(auth.MissingKey, match="OPENAI_API_KEY"):
        auth.openai_headers()


def test_storage_credential_uses_the_account_key(monkeypatch):
    pytest.importorskip("azure.core")
    monkeypatch.setenv("UC3_AUTH_MODE", "keys")
    monkeypatch.setenv("STORAGE_ACCOUNT_KEY", base64.b64encode(b"x" * 64).decode())
    cred = auth.storage_credential("uc3apstpzhlfs")
    assert cred.named_key.name == "uc3apstpzhlfs"


def test_acs_hmac_signature():
    key = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()
    url = "https://uc3ap-acs.communication.azure.com/emails:send?api-version=2023-03-31"
    body = b'{"a":1}'
    date = "Wed, 16 Dec 2026 00:00:00 GMT"
    h = auth.acs_hmac_headers("post", url, body, key, date=date)
    content_hash = base64.b64encode(hashlib.sha256(body).digest()).decode()
    assert h["x-ms-content-sha256"] == content_hash and h["x-ms-date"] == date
    to_sign = f"POST\n/emails:send?api-version=2023-03-31\n{date};uc3ap-acs.communication.azure.com;{content_hash}"
    sig = base64.b64encode(hmac.new(base64.b64decode(key), to_sign.encode(), hashlib.sha256).digest()).decode()
    assert h["Authorization"] == f"HMAC-SHA256 SignedHeaders=x-ms-date;host;x-ms-content-sha256&Signature={sig}"


def test_email_signs_the_exact_bytes_it_sends(monkeypatch):
    from uc3jobs import email

    sent = {}

    class Resp:
        headers = {"operation-id": "op-1"}

        def raise_for_status(self):
            pass

    def fake_post(url, data=None, headers=None, timeout=None, **kw):
        sent.update(url=url, data=data, headers=headers)
        return Resp()

    monkeypatch.setenv("UC3_AUTH_MODE", "keys")
    monkeypatch.setenv("ACS_KEY", base64.b64encode(b"k" * 32).decode())
    monkeypatch.setattr(email.requests, "post", fake_post)
    op = email.send("https://acs.example.communication.azure.com", "DoNotReply@x.azurecomm.net",
                    ["a@team.test"], "s", "t", ["a@team.test"])
    assert op == "op-1"
    assert sent["headers"]["x-ms-content-sha256"] == base64.b64encode(hashlib.sha256(sent["data"]).digest()).decode()
    assert json.loads(sent["data"])["recipients"]["to"] == [{"address": "a@team.test"}]
    assert "api-version=" in sent["url"]


def test_settings_never_hold_keys():
    text = (ROOT / "services" / "common" / "uc3common" / "settings.py").read_text(encoding="utf-8")
    for name in ("STORAGE_ACCOUNT_KEY", "OPENAI_API_KEY", "DOCINT_KEY", "ACS_KEY", "JWT_SIGNING_KEY"):
        assert name not in text


def test_no_code_logs_or_returns_key_values():
    for p in (ROOT / "services").rglob("*.py"):
        for line in p.read_text(encoding="utf-8").splitlines():
            if re.search(r"log\w*\.(info|warning|error|debug|exception)\(", line):
                assert not re.search(r"_KEY|api-key|AccountKey|jwt", line, re.I), (p.name, line)


def test_scripts_handle_both_modes():
    scripts = ROOT / "scripts"
    deploy = (scripts / "deploy.sh").read_text(encoding="utf-8")
    assert "keys_mode || roles_in_place" in deploy and "check_key_access" in deploy
    assert "--secret-name jwt-signing-key" in deploy
    assert "--auth-mode \"$(keys_mode && echo key || echo login)\"" in (scripts / "status.sh").read_text(encoding="utf-8")
    rotate = (scripts / "rotate-keys.sh").read_text(encoding="utf-8")
    for what in ("storage account keys renew", "cognitiveservices account keys regenerate", "communication regenerate-key",
                 "acr credential renew"):
        assert what in rotate
    assert all(" -o none" in l for l in rotate.splitlines() if re.search(r"renew |regenerate", l) and l.startswith("az "))


def test_scripts_read_booleans_in_any_case():
    # az prints Bicep booleans as 'true' or 'True' depending on the CLI version (0.4.1 bug in status.sh).
    for p in (ROOT / "scripts").glob("*.sh"):
        for line in p.read_text(encoding="utf-8").splitlines():
            if re.search(r'= "True" \]', line):
                assert '= "true" ]' in line, (p.name, line)


def test_proof_step_details_are_always_json_text():
    from uc3jobs import proof

    results = []
    proof._step(results, "sql: connect", lambda: object())
    proof._step(results, "sql: start run", lambda: 2)
    proof._step(results, "email", lambda: ("skipped", "no list"))
    json.dumps(results)  # must not raise
    assert [r["detail"] for r in results] == ["object", "2", "no list"]
