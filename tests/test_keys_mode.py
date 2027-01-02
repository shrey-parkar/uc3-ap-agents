"""Keys mode (release 0.4.1): the switch, which app gets which key, request signing, no leaks."""
from __future__ import annotations

import base64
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
    "jobPayment": "concat(secretAcr, secretStorage, secretStorageConn, secretOpenAi, secretSmtp)",
    "jobFollowup": "concat(secretAcr, secretStorage, secretSmtp)",
    "jobProof": "concat(secretAcr, secretStorage, secretOpenAi, secretDocInt, secretSmtp)",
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
        for env in ("STORAGE_ACCOUNT_KEY", "OPENAI_API_KEY", "DOCINT_KEY", "SMTP_PASSWORD", "JWT_SIGNING_KEY", "envStorage"):
            assert env not in block, (res, env)


def test_invoice_agent_cannot_send_email_and_payment_has_no_document_intelligence():
    assert "envSmtp" not in _resource_block("jobInvoice") and "secretSmtp" not in _resource_block("jobInvoice")
    assert "secretSmtp" not in _resource_block("api")
    assert "envDocInt" not in _resource_block("jobPayment")


def test_keys_are_only_read_in_keys_mode():
    for line in CA.splitlines():
        if re.search(r"listKeys\(\)|listCredentials\(\)", line) and "law.listKeys" not in line:
            assert line.lstrip().startswith(("var secret", "value:")), line
    for var in ("secretAcr", "secretStorage", "secretStorageConn", "secretOpenAi", "secretDocInt", "secretJwt"):
        m = re.search(rf"var {var} = ([^\n]+)", CA)
        assert m and m.group(1).startswith("useKeys"), var
    # The SMTP password is not an Azure key: a secure parameter, used in both modes, never read with listKeys.
    assert "var secretSmtp = empty(smtpPassword) ? [] :" in CA and "@secure()\nparam smtpPassword string" in CA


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


def test_email_goes_by_smtp_to_allow_listed_addresses_only(monkeypatch):
    from types import SimpleNamespace

    from uc3jobs import email

    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent.update(host=host, port=port)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            sent["tls"] = True

        def login(self, user, password):
            sent.update(user=user, password_given=bool(password))

        def send_message(self, msg):
            sent["msg"] = msg

    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    s = SimpleNamespace(smtp_host="smtp.gmail.com", smtp_port=587, smtp_user="team@example.test",
                        email_sender="team@example.test", email_allow_list=["a@team.test"])
    msg_id = email.send(s, ["a@team.test"], "s", "t", smtp_factory=FakeSMTP)
    assert msg_id and sent["tls"] and sent["host"] == "smtp.gmail.com" and sent["port"] == 587
    assert sent["password_given"] and sent["msg"]["To"] == "a@team.test"
    with pytest.raises(Exception):
        email.send(s, ["stranger@example.com"], "s", "t", smtp_factory=FakeSMTP)


def test_settings_never_hold_keys():
    text = (ROOT / "services" / "common" / "uc3common" / "settings.py").read_text(encoding="utf-8")
    for name in ("STORAGE_ACCOUNT_KEY", "OPENAI_API_KEY", "DOCINT_KEY", "SMTP_PASSWORD", "JWT_SIGNING_KEY"):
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
    for what in ("storage account keys renew", "cognitiveservices account keys regenerate", "acr credential renew"):
        assert what in rotate
    assert "App passwords" in rotate  # Gmail app password: rotated by hand
    assert "read -r -s" in deploy and "--secret-name smtp-password" in deploy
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
