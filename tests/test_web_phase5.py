"""The website (Phase 4-5): build setup, nginx proxy and security headers, labels in step with the API."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "services" / "web"
APP = WEB / "app"


def test_reproducible_build_inputs():
    pkg = json.loads((APP / "package.json").read_text(encoding="utf-8"))
    assert pkg["scripts"]["build"] == "vite build"
    assert (APP / "package-lock.json").exists(), "npm ci needs the lock file"
    docker = (WEB / "Dockerfile").read_text(encoding="utf-8")
    assert "npm ci" in docker and "FROM nginxinc/nginx-unprivileged" in docker and "COPY --from=build /src/dist/" in docker
    ignore = (ROOT / "services" / ".dockerignore").read_text(encoding="utf-8")
    assert "web/app/node_modules" in ignore


def test_nginx_proxies_the_api_with_safe_headers():
    conf = (WEB / "templates" / "default.conf.template").read_text(encoding="utf-8")
    assert "location /api/" in conf and "proxy_pass ${API_URL}/;" in conf and "proxy_ssl_server_name on" in conf
    assert "client_max_body_size 110m" in conf
    for header in ("Content-Security-Policy", "X-Frame-Options DENY", "X-Content-Type-Options nosniff"):
        assert header in conf
    assert "listen 8080" in conf


def test_web_labels_cover_every_gate_reason():
    import sys

    sys.path.insert(0, str(ROOT / "services" / "api"))
    try:
        from app import gate  # noqa: PLC0415
    finally:
        sys.path.remove(str(ROOT / "services" / "api"))
    labels = (APP / "src" / "labels.js").read_text(encoding="utf-8")
    for code in gate.REASONS:
        assert re.search(rf"\b{code}:", labels), f"web has no text for gate reason {code}"
    for result in ("accepted", "already_uploaded", "cross_outlet_copy", "rejected", "retry", "failed"):
        assert re.search(rf"\b{result}:", labels), result


def test_web_batches_fit_the_api_and_nginx_limits():
    upload = (APP / "src" / "pages" / "Upload.jsx").read_text(encoding="utf-8")
    per_request = int(re.search(r"MAX_FILES_PER_REQUEST = (\d+)", upload).group(1))
    routes = (ROOT / "services" / "api" / "app" / "routes.py").read_text(encoding="utf-8")
    api_max = int(re.search(r"MAX_FILES_PER_REQUEST = (\d+)", routes).group(1))
    assert per_request <= api_max
    assert "40 * 1024 * 1024" in upload  # ≤ 110 MB nginx limit even with one 10 MB+ file alone


def test_token_kept_only_for_the_tab():
    api_js = (APP / "src" / "api.js").read_text(encoding="utf-8")
    assert "sessionStorage" in api_js and "localStorage" not in api_js


@pytest.mark.skipif(not (APP / "node_modules").exists() or not shutil.which("npm"), reason="run npm ci in services/web/app")
def test_web_builds():
    # shutil.which gives npm.cmd on Windows; a bare "npm" only works on Linux and macOS
    proc = subprocess.run([shutil.which("npm"), "run", "build"], cwd=APP, capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr
