"""Entry point for every job.

  python -m uc3jobs invoice-agent [--watch [SECONDS]]   one pass over the intake queue (Azure), or keep polling
  python -m uc3jobs payment-agent [--watch [SECONDS] | --now]
  python -m uc3jobs followup [--every MINUTES]          one pass (Azure: every 15 min by schedule), or repeat
  python -m uc3jobs proof                               deployment proof (status.sh --prove, or on a laptop)

--watch / --every / --now are for laptops (Stage A). In Azure the jobs run once per start.
"""
from __future__ import annotations

import sys
import time

from uc3common.settings import get_settings
from uc3common.telemetry import setup

JOBS = ("invoice-agent", "payment-agent", "followup", "proof")


def _job(name: str):
    if name == "proof":
        from .proof import run
    elif name == "invoice-agent":
        from .invoice import run
    elif name == "payment-agent":
        from .payment import run
    else:
        from .followup import run
    return run


def parse(argv: list[str]) -> tuple[str, float | None, bool] | None:
    if not argv or argv[0] not in JOBS:
        return None
    job, rest = argv[0], argv[1:]
    repeat: float | None = None
    now = False
    i = 0
    while i < len(rest):
        flag = rest[i]
        val = rest[i + 1] if i + 1 < len(rest) and rest[i + 1].replace(".", "", 1).isdigit() else None
        if flag == "--watch" and job in ("invoice-agent", "payment-agent"):
            repeat = float(val) if val else 10.0
        elif flag == "--every" and job == "followup":
            repeat = float(val or 15) * 60
        elif flag == "--now" and job == "payment-agent":
            now = True
        else:
            return None
        i += 2 if val else 1
    return job, repeat, now


def main(argv: list[str]) -> int:
    parsed = parse(argv)
    if parsed is None:
        print(__doc__, file=sys.stderr)
        return 2
    job, repeat, now = parsed
    settings = get_settings()
    log = setup(job)
    if now:
        from .payment import run_once

        run_once(settings, "run_now")
        return 0
    run = _job(job)
    if repeat is None:
        return run(settings)
    log.info("%s: repeating every %.0f s (Ctrl+C to stop); queue %s", job, repeat,
             settings.payment_queue_name if job == "payment-agent" else settings.queue_name)
    try:
        while True:
            try:
                run(settings)
            except Exception:  # keep the local loop alive; the error is logged with details
                log.exception("%s pass failed", job)
            time.sleep(repeat)
    except KeyboardInterrupt:
        log.info("stopped")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
