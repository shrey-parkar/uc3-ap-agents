"""Entry point for every job: `python -m uc3jobs <invoice-agent|payment-agent|followup|proof>`."""
from __future__ import annotations

import sys

from uc3common.settings import get_settings
from uc3common.telemetry import setup

JOBS = ("invoice-agent", "payment-agent", "followup", "proof")


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in JOBS:
        print(f"usage: python -m uc3jobs <{'|'.join(JOBS)}>", file=sys.stderr)
        return 2
    job = argv[0]
    settings = get_settings()
    setup(job)
    if job == "proof":
        from .proof import run
        return run(settings)
    # One package per job, each owned by one person (docs/WORK_PLAN.md).
    if job == "invoice-agent":
        from .invoice import run
    elif job == "payment-agent":
        from .payment import run
    else:
        from .followup import run
    return run(settings)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
