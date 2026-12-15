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
    from . import hello
    return {"invoice-agent": hello.invoice_agent, "payment-agent": hello.payment_agent,
            "followup": hello.followup}[job](settings)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
