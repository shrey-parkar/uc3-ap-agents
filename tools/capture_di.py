"""Record Document Intelligence results once, so P2 can build the Invoice Agent offline (Phase 6).

Run by the lead in Cloud Shell through scripts/capture-di.sh (it supplies the endpoint and key in
environment variables; the key is never printed or saved). Output, committed to git:
  data/fixtures/di/<sha256[:2]>/<sha256>/<model>.json.gz      raw analyze result, as Azure returned it
  data/fixtures/di/index.csv                                   file, split, sha256, model, pages, seconds
Files are sent the way ap-api stores them (iPhone HEIC converted to JPEG by the intake gate).
Only the BUILD split is captured: the 53 held-out test files are never used while building.
Already-captured results are skipped, so the script can be re-run after an interruption.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))
from app import gate  # noqa: E402  (the same gate ap-api runs)

API_VERSION = "2024-11-30"
UPLOADS = ROOT / "data" / "generated" / "uploads"
OUT = ROOT / "data" / "fixtures" / "di"
COMPARE_MODELS = ("prebuilt-read", "prebuilt-layout", "prebuilt-invoice", "prebuilt-receipt")


def analyze(endpoint: str, key: str, model: str, data: bytes, timeout_s: int = 180) -> dict:
    url = f"{endpoint.rstrip('/')}/documentintelligence/documentModels/{model}:analyze"
    headers = {"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/octet-stream"}
    for attempt in range(5):
        resp = requests.post(url, params={"api-version": API_VERSION}, headers=headers, data=data, timeout=60)
        if resp.status_code != 429:
            break
        time.sleep(int(resp.headers.get("Retry-After", "5")) + attempt)
    resp.raise_for_status()
    op = resp.headers["Operation-Location"]
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        time.sleep(2)
        poll = requests.get(op, headers={"Ocp-Apim-Subscription-Key": key}, timeout=30)
        if poll.status_code == 429:
            continue
        poll.raise_for_status()
        body = poll.json()
        if body.get("status") == "succeeded":
            return body
        if body.get("status") == "failed":
            raise RuntimeError(f"{model} failed: {json.dumps(body.get('error'))[:300]}")
    raise TimeoutError(f"{model} did not finish in {timeout_s}s")


def plan() -> list[tuple[str, str, str]]:
    """(file, split, model) jobs: prebuilt-read for every accepted build file; all four models for the
    15 comparison files (all of them are build files)."""
    rows = list(csv.DictReader((ROOT / "data/generated/manifest.csv").open(encoding="utf-8")))
    compare = set((ROOT / "data/generated/di_comparison_sample.txt").read_text(encoding="utf-8").split())
    jobs = []
    for r in rows:
        if r["split"] != "build" or r["intake"] not in ("accepted", "duplicate"):
            continue
        models = COMPARE_MODELS if r["file"] in compare else ("prebuilt-read",)
        jobs += [(r["file"], r["split"], m) for m in models]
    return jobs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="only count files and pages")
    ap.add_argument("--limit", type=int, default=0, help="stop after N new results (testing)")
    args = ap.parse_args()
    if not UPLOADS.exists():
        print("data/generated/uploads is missing: run python tools/gen/build.py first", file=sys.stderr)
        return 2
    endpoint, key = os.environ.get("UC3_DI_ENDPOINT", ""), os.environ.get("UC3_DI_KEY", "")
    if not args.dry_run and not (endpoint and key):
        print("UC3_DI_ENDPOINT and UC3_DI_KEY must be set (scripts/capture-di.sh does this)", file=sys.stderr)
        return 2

    limits = gate.Limits()
    jobs = plan()
    index_path = OUT / "index.csv"
    OUT.mkdir(parents=True, exist_ok=True)
    known = set()
    if index_path.exists():
        known = {(r["file"], r["model"]) for r in csv.DictReader(index_path.open(encoding="utf-8"))}
    new_index = index_path.open("a", newline="", encoding="utf-8")
    writer = csv.writer(new_index)
    if not known:
        writer.writerow(["file", "split", "sha256", "model", "pages", "seconds"])

    pages_total, done = 0, 0
    for file, split, model in jobs:
        raw = (UPLOADS / file).read_bytes()
        checked = gate.check(file.split("/", 1)[1], raw, limits)
        if not checked.ok:
            continue
        pages_total += checked.page_count or 1
        if args.dry_run or (file, model) in known:
            continue
        sha = gate.sha256(raw)
        target = OUT / sha[:2] / sha / f"{model}.json.gz"
        started = time.time()
        result = analyze(endpoint, key, model, checked.content)
        target.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(target, "wt", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
        writer.writerow([file, split, sha, model, checked.page_count or 1, round(time.time() - started, 1)])
        new_index.flush()
        done += 1
        print(f"  {done:4d}  {model:17s} {file}")
        if args.limit and done >= args.limit:
            break
    new_index.close()
    cost_usd = pages_total * 0.0015  # Read price; the 15 comparison files add about $0.5
    print(f"{len(jobs)} jobs, {pages_total} pages; new results: {done}; Read cost ≈ ${cost_usd:.2f} (₹{cost_usd * 95:.0f})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
