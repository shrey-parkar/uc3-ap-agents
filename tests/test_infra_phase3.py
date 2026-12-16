"""Checks on the Phase 3 infrastructure code: it compiles, it follows our rules, no secrets."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INFRA = ROOT / "infra"
SCRIPTS = ROOT / "scripts"


def _bicep() -> str | None:
    for candidate in (os.environ.get("BICEP"), shutil.which("bicep"), str(Path.home() / ".azure/bin/bicep"),
                      "/tmp/tools/bicep"):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


@pytest.fixture(scope="module")
def arm() -> dict:
    bicep = _bicep()
    if not bicep:
        pytest.skip("bicep CLI not installed")
    proc = subprocess.run([bicep, "build", str(INFRA / "main.bicep"), "--stdout"],
                          capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, proc.stderr
    problems = [l for l in proc.stderr.splitlines() if ": Warning " in l or ": Error " in l]
    assert not problems, "\n".join(problems)
    return json.loads(proc.stdout)


def _all_resources(template: dict) -> list[dict]:
    found = []
    res = template.get("resources", {})
    for r in (res.values() if isinstance(res, dict) else res):
        found.append(r)
        inner = r.get("properties", {}).get("template")
        if r.get("type") == "Microsoft.Resources/deployments" and inner:
            found.extend(_all_resources(inner))
    return found


def test_bicep_compiles_without_warnings(arm):
    assert arm["$schema"].endswith("deploymentTemplate.json#")


def test_every_planned_resource_type_is_present(arm):
    types = {r["type"] for r in _all_resources(arm)}
    for t in [
        "Microsoft.ManagedIdentity/userAssignedIdentities", "Microsoft.OperationalInsights/workspaces",
        "Microsoft.Insights/components", "Microsoft.Storage/storageAccounts",
        "Microsoft.Storage/storageAccounts/blobServices/containers",
        "Microsoft.Storage/storageAccounts/queueServices/queues", "Microsoft.EventGrid/systemTopics",
        "Microsoft.EventGrid/systemTopics/eventSubscriptions", "Microsoft.Sql/servers",
        "Microsoft.Sql/servers/databases", "Microsoft.KeyVault/vaults", "Microsoft.ContainerRegistry/registries",
        "Microsoft.Communication/emailServices", "Microsoft.Communication/emailServices/domains",
        "Microsoft.Communication/communicationServices", "Microsoft.App/managedEnvironments",
        "Microsoft.App/containerApps", "Microsoft.App/jobs",
    ]:
        assert t in types, f"missing {t}"


def test_no_role_assignments_in_bicep(arm):
    """Role assignments live in scripts/roles.sh so a Contributor can deploy everything else."""
    assert "Microsoft.Authorization/roleAssignments" not in {r["type"] for r in _all_resources(arm)}


def test_security_settings_in_source():
    text = {p.name: p.read_text(encoding="utf-8") for p in (INFRA / "modules").glob("*.bicep")}
    assert "azureADOnlyAuthentication: true" in text["sql.bicep"]
    assert "param adminUserEnabled bool = false" in text["acr.bicep"]  # on only in keys mode
    assert "enableRbacAuthorization: true" in text["keyvault.bicep"]
    assert "allowBlobPublicAccess: false" in text["storage.bicep"]
    assert "minimumTlsVersion: 'TLS1_2'" in text["storage.bicep"]
    assert "subjectBeginsWith: '/blobServices/default/containers/documents/'" in text["eventgrid.bicep"]
    assert "includedEventTypes: [ 'Microsoft.Storage.BlobCreated' ]" in text["eventgrid.bicep"]
    apps = text["containerapps.bicep"]
    assert apps.count("external: false") == 2, "both mock systems must be internal-only"
    assert "maxExecutions: 4" in apps and "cronExpression: '0 5 * * 1'" in apps


def test_roles_script_covers_the_access_plan():
    roles = (SCRIPTS / "roles.sh").read_text(encoding="utf-8")
    expected = [
        ("api", "Storage Queue Data Message Sender"), ("api", "Key Vault Secrets User"),
        ("invoice", "Storage Blob Data Reader"), ("invoice", "Storage Queue Data Message Processor"),
        ("invoice", "Cognitive Services OpenAI User"), ("invoice", "Cognitive Services User"),
        ("payment", "Communication and Email Service Owner"), ("followup", "Communication and Email Service Owner"),
    ]
    for who, role in expected:
        assert re.search(rf'sp {who}\s+"{re.escape(role)}"', roles), f"{who} lacks {role}"
    # The invoice agent must never write originals or send email.
    assert not re.search(r'sp invoice\s+"Storage Blob Data Contributor"\s+"\$\(blob_scope documents\)"', roles)
    assert not re.search(r'sp invoice\s+"Communication', roles)


SECRET_PATTERNS = [
    re.compile(r"AccountKey=[A-Za-z0-9+/=]{20,}"),
    re.compile(r"(?i)(password|secret|apikey|api_key)\s*[:=]\s*['\"][^'\"$\n]{8,}['\"]"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b[0-9a-f]{32}\b"),  # Cognitive Services keys look like this
]


@pytest.mark.parametrize("path", sorted([*INFRA.rglob("*.bicep*"), INFRA / "config.env", *SCRIPTS.glob("*.sh"),
                                         *(ROOT / "services").rglob("*.py")]), ids=lambda p: p.name)
def test_no_secrets_in_source(path):
    text = path.read_text(encoding="utf-8")
    for pat in SECRET_PATTERNS:
        assert not pat.search(text), f"possible secret in {path.relative_to(ROOT)}: {pat.pattern}"


def test_scripts_pass_shellcheck():
    if not shutil.which("shellcheck"):
        pytest.skip("shellcheck not installed")
    proc = subprocess.run(["shellcheck", "-x", "-S", "warning", *map(str, SCRIPTS.glob("*.sh"))],
                          capture_output=True, text=True, cwd=ROOT)
    assert proc.returncode == 0, proc.stdout


def test_scripts_are_executable():
    for p in SCRIPTS.glob("*.sh"):
        if p.name != "lib.sh":
            assert os.access(p, os.X_OK), f"{p.name} is not executable"
