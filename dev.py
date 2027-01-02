#!/usr/bin/env python3
"""Run UC3 on your laptop against the live Azure services (Stage A). No shell scripts needed.

  python dev.py setup            install packages, create .env.local from the example, local login key, npm ci
  python dev.py check            are the keys in .env.local? create the local queues, then run the proof
  python dev.py start            API (8000) + mock systems (8101) + web (5173), one window, Ctrl+C stops all
  python dev.py start api|mock|web
  python dev.py start invoice    Invoice Agent, polls new-documents-local every 10 s   (owner: P2 only)
  python dev.py start payment    Payment Agent, polls payment-runs-local              (owner: P3 only)
  python dev.py start followup   follow-up job every 15 minutes                       (owner: P4 only, ONE in total)
  python dev.py run-payment      one payment run straight away (same as the owner's Run now)
  python dev.py db-check         SQL Server compiles every SQL statement of the code (changes nothing)
  python dev.py test             the offline test suite (no Azure needed)

The same commands are in VS Code: Terminal → Run Task… (.vscode/tasks.json).
Keys live only in .env.local (git-ignored). This script never prints a key value.
"""
from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env.local"
EXAMPLE = ROOT / ".env.local.example"
SVC = ROOT / "services"
KEYS = ("STORAGE_ACCOUNT_KEY", "OPENAI_API_KEY", "DOCINT_KEY", "SMTP_PASSWORD", "JWT_SIGNING_KEY")
REQUIRED = ("SQL_SERVER", "SQL_DATABASE", "STORAGE_ACCOUNT", "QUEUE_NAME", "PAYMENT_QUEUE_NAME", "OPENAI_BASE_URL",
            "DOCINT_ENDPOINT", "UC3_AUTH_MODE")
OWNERS = {"invoice": "P2", "payment": "P3", "followup": "P4"}
COLOURS = {"api": "36", "mock": "35", "web": "32", "invoice": "33", "payment": "34", "followup": "31"}


# ------------------------------------------------------------------------------------------- helpers
def say(msg: str) -> None:
    print(f"[dev] {msg}", flush=True)


def die(msg: str) -> None:
    print(f"[dev] ERROR: {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def read_env(path: Path = ENV_FILE) -> dict[str, str]:
    """KEY=value lines; # comments; optional quotes. Values are never printed."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1]
        out[k.strip()] = v
    return out


def set_env_value(path: Path, key: str, value: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith(f"{key}="):
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    if not ENV_FILE.exists():
        die("no .env.local yet: run  python dev.py setup")
    env = dict(os.environ)
    env.update(read_env())
    env["UC3_ENV_FILE"] = str(ENV_FILE)
    env["PYTHONPATH"] = os.pathsep.join([str(SVC / "common"), env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    env["PYTHONUNBUFFERED"] = "1"
    env.update(extra or {})
    return env


def run(cmd: list[str], cwd: Path = ROOT, env: dict | None = None) -> int:
    return subprocess.call(cmd, cwd=str(cwd), env=env)


def npm() -> str:
    exe = shutil.which("npm") or shutil.which("npm.cmd")
    if not exe:
        die("Node.js (npm) not found. Install Node 20 or 22 LTS from nodejs.org, then run setup again.")
    return exe


# ------------------------------------------------------------------------------------------- setup
def setup() -> None:
    if sys.version_info < (3, 11):
        die(f"Python 3.11 or newer is needed (this is {sys.version.split()[0]}).")
    if sys.prefix == sys.base_prefix:
        say("Tip: use a virtual environment first:  python -m venv .venv  then activate it, then run setup again.")
    say("Installing Python packages (API, agents, mock systems, tests)…")
    for req in ("services/api/requirements.txt", "services/worker/requirements.txt", "services/mock/requirements.txt",
                "requirements-dev.txt"):
        if run([sys.executable, "-m", "pip", "install", "-q", "-r", req]) != 0:
            die(f"pip install -r {req} failed")
    if not ENV_FILE.exists():
        shutil.copyfile(EXAMPLE, ENV_FILE)
        say("Created .env.local from .env.local.example (git-ignored).")
    if not read_env().get("JWT_SIGNING_KEY"):
        # Only for the API on THIS laptop: a sign-in made here does not work anywhere else.
        set_env_value(ENV_FILE, "JWT_SIGNING_KEY", secrets.token_urlsafe(64))
        say("Made a local login signing key in .env.local.")
    say("Installing the web app (npm ci)…")
    if run([npm(), "ci", "--no-audit", "--no-fund"], cwd=SVC / "web" / "app") != 0:
        die("npm ci failed")
    if not shutil.which("az") and not shutil.which("az.cmd"):
        say("Azure CLI not found: install it, then  az login --allow-no-subscriptions  (SQL uses your Entra sign-in).")
    # SQL driver: ODBC Driver 18/17 if installed (needs admin rights), otherwise Microsoft's mssql-python,
    # which installs with pip alone. uc3common.sql picks whichever is there.
    odbc = ""
    try:
        import pyodbc

        odbc = next((d for d in pyodbc.drivers() if d in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server")), "")
    except Exception:
        pass
    if odbc:
        say(f"SQL driver: {odbc}.")
    else:
        say("No ODBC driver for SQL Server: installing mssql-python instead (no admin rights needed)…")
        if run([sys.executable, "-m", "pip", "install", "-q", "mssql-python"]) != 0:
            die("pip install mssql-python failed")
        say("SQL driver: mssql-python.")
    missing = [k for k in KEYS[:4] if not read_env().get(k)]
    say("Setup done." + (f" Still empty in .env.local: {', '.join(missing)} (P1 gives them to you in person)."
                         if missing else " Next: python dev.py check"))


# ------------------------------------------------------------------------------------------- check
def check() -> None:
    env = read_env()
    if not env:
        die("no .env.local yet: run  python dev.py setup")
    bad = [k for k in REQUIRED if not env.get(k)]
    if bad:
        die(f"empty in .env.local: {', '.join(bad)}")
    for k in KEYS:
        say(f"{k:<20} {'set' if env.get(k) else 'EMPTY'}")
    if env.get("QUEUE_NAME") == "new-documents" or env.get("PAYMENT_QUEUE_NAME") == "payment-runs":
        die("on a laptop QUEUE_NAME must be new-documents-local and PAYMENT_QUEUE_NAME payment-runs-local "
            "(the Azure queues belong to the deployed agents).")
    say("Creating the local queues if they are missing…")
    if run([sys.executable, str(ROOT / "tools" / "local" / "ensure_queues.py")], env=child_env()) != 0:
        die("could not reach the storage queues: check STORAGE_ACCOUNT and STORAGE_ACCOUNT_KEY")
    say("Running the proof (SQL, storage, queue, model, Document Intelligence, one test email)…")
    rc = run([sys.executable, "-m", "uc3jobs", "proof"], cwd=SVC / "worker",
             env=child_env({"SERVICE_NAME": "proof",
                            "PYTHONPATH": os.pathsep.join([str(SVC / "common"), str(SVC / "worker")])}))
    say("All checks passed." if rc == 0 else "Some checks failed: read the lines above (docs/LOCAL_RUN.md, Problems).")
    sys.exit(rc)


# ------------------------------------------------------------------------------------------- start
def part_command(part: str) -> tuple[list[str], Path, dict[str, str]]:
    py = sys.executable
    if part == "api":
        return ([py, "-m", "uvicorn", "app.main:app", "--port", "8000", "--reload", "--reload-dir", "app",
                 "--reload-dir", str(SVC / "common")], SVC / "api", {"SERVICE_NAME": "ap-api"})
    if part == "mock":
        return ([py, "-m", "uvicorn", "app.main:app", "--port", "8101"], SVC / "mock", {"SERVICE_NAME": "local"})
    if part == "web":
        return ([npm(), "run", "dev", "--", "--port", "5173", "--strictPort"], SVC / "web" / "app",
                {"UC3_API_URL": "http://localhost:8000"})
    if part == "invoice":
        return ([py, "-m", "uc3jobs", "invoice-agent", "--watch", "10"], SVC / "worker", {"SERVICE_NAME": "invoice-agent"})
    if part == "payment":
        return ([py, "-m", "uc3jobs", "payment-agent", "--watch", "15"], SVC / "worker", {"SERVICE_NAME": "payment-agent"})
    if part == "followup":
        return ([py, "-m", "uc3jobs", "followup", "--every", "15"], SVC / "worker", {"SERVICE_NAME": "followup"})
    die(f"unknown part {part!r} (api, mock, web, invoice, payment, followup)")
    raise SystemExit


def _pump(name: str, proc: subprocess.Popen) -> None:
    colour = COLOURS.get(name, "0")
    tag = f"\x1b[{colour}m{name:>8}\x1b[0m |" if sys.stdout.isatty() else f"{name:>8} |"
    for line in iter(proc.stdout.readline, b""):
        sys.stdout.write(f"{tag} {line.decode('utf-8', 'replace').rstrip()}\n")
        sys.stdout.flush()


def start(parts: list[str]) -> None:
    parts = parts or ["api", "mock", "web"]
    for p in parts:
        if p in OWNERS:
            say(f"{p}: only {OWNERS[p]} runs this one (shared database; Stage A rule).")
    env_vals = read_env()
    if not env_vals.get("QUEUE_NAME", "").endswith("-local") or not env_vals.get("PAYMENT_QUEUE_NAME", "").endswith("-local"):
        die("QUEUE_NAME / PAYMENT_QUEUE_NAME in .env.local must end in -local on a laptop")
    procs: list[tuple[str, subprocess.Popen]] = []
    import signal

    def _stop(*_):
        raise KeyboardInterrupt

    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)
    try:
        for p in parts:
            cmd, cwd, extra = part_command(p)
            extra_path = {"PYTHONPATH": os.pathsep.join([str(SVC / "common"), str(cwd)])} if p != "web" else {}
            proc = subprocess.Popen(cmd, cwd=str(cwd), env=child_env({**extra, **extra_path}),
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            procs.append((p, proc))
            threading.Thread(target=_pump, args=(p, proc), daemon=True).start()
        if "web" in parts:
            say("Open http://localhost:5173  (API http://localhost:8000/docs). Ctrl+C stops everything.")
        while True:
            for name, proc in procs:
                if proc.poll() is not None:
                    say(f"{name} stopped (exit {proc.returncode}); stopping the rest.")
                    raise KeyboardInterrupt
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for _, proc in procs:
            if proc.poll() is None:
                proc.terminate()
        for _, proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        say("stopped.")


# ------------------------------------------------------------------------------------------- main
def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "setup":
        setup()
    elif cmd == "check":
        check()
    elif cmd == "start":
        start(rest)
    elif cmd == "run-payment":
        sys.exit(run([sys.executable, "-m", "uc3jobs", "payment-agent", "--now"], cwd=SVC / "worker",
                     env=child_env({"SERVICE_NAME": "payment-agent",
                                    "PYTHONPATH": os.pathsep.join([str(SVC / "common"), str(SVC / "worker")])})))
    elif cmd == "db-check":
        sys.exit(run([sys.executable, str(ROOT / "tools" / "local" / "db_smoke.py")], env=child_env()))
    elif cmd == "test":
        sys.exit(run([sys.executable, "-m", "pytest", "-q", *rest]))
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
