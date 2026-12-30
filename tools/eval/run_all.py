"""Export from the live database, score both agents, write the report.

  python tools/eval/run_all.py [--split build|test|all] [--since YYYY-MM-DD]

Read-only on the database. Results go to local/eval/ (git-ignored).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import export  # noqa: E402
import report  # noqa: E402
import score_invoice  # noqa: E402
import score_payment  # noqa: E402


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="build", choices=["build", "test", "all"])
    ap.add_argument("--since", default="2000-01-01")
    args = ap.parse_args(argv)
    if args.split == "test":
        print("Running the TEST split: do this once, at the end, after tuning on build.")
    rc = export.main(["--since", args.since])
    rc |= score_invoice.main(["--split", args.split])
    rc |= score_payment.main(["--split", args.split])
    rc |= report.main()
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
