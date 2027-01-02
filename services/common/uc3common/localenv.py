"""Stage A: read `.env.local` on a laptop, so the same code runs locally and in Azure.

- Only when NOT running in Azure (Container Apps sets IDENTITY_ENDPOINT) and not under pytest.
- Never overrides a variable that is already set (the shell, VS Code or `dev.py` win).
- The file is found at UC3_ENV_FILE, or as `.env.local` in the current folder or a parent folder.
- Values are never printed or logged; `.env.local` is git-ignored because it may hold keys.

Format: KEY=value per line; `#` starts a comment line; optional single or double quotes around the
value; `export KEY=value` is accepted.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")
_loaded: Path | None = None


def find_env_file(start: Path | None = None) -> Path | None:
    explicit = os.environ.get("UC3_ENV_FILE", "").strip()
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents[:5]):
        candidate = folder / ".env.local"
        if candidate.is_file():
            return candidate
    return None


def parse(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            continue
        key, value = m.group(1), m.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:  # inline comment after an unquoted value
            value = value.split(" #", 1)[0].rstrip()
        values[key] = value
    return values


def load_local_env(start: Path | None = None) -> Path | None:
    """Load `.env.local` once per process. Returns the file used, or None."""
    global _loaded
    if _loaded is not None:
        return _loaded
    if os.environ.get("IDENTITY_ENDPOINT") or os.environ.get("UC3_NO_ENV_FILE") == "1" or "pytest" in sys.modules:
        return None
    path = find_env_file(start)
    if path is None:
        return None
    for key, value in parse(path.read_text(encoding="utf-8")).items():
        if key not in os.environ:
            os.environ[key] = value
    _loaded = path
    return path
