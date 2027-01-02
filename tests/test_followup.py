"""Follow-up job: housekeeping (stuck uploads, re-queue) and the payment clock (weekly trigger, next version,
close-out, reminders). A small scripted connection answers each SQL constant; the SQL itself is checked
against the migrations in test_books_sql.py."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "services" / "worker", ROOT / "services" / "common"):
    sys.path.insert(0, str(p))

from uc3jobs.followup import housekeeping, reminders  # noqa: E402

SETTINGS = SimpleNamespace(storage_account="acct", web_url="http://localhost:5173")


class Cur:
    def __init__(self, conn):
        self.conn, self.rows, self.description = conn, [], None

    def execute(self, sql, *params):
        self.conn.log.append((sql, params))
        if sql.startswith("INSERT INTO audit.audit_events"):
            key = params[-1]
            if key and key in self.conn.keys:
                raise RuntimeError("unique dedupe_key")
            if key:
                self.conn.keys.add(key)
            self.conn.events.append(params[2])
            self.rows = []
            return self
        cols, rows = self.conn.answer(sql, params)
        self.description = [(c,) for c in cols] if cols else None
        self.rows = rows
        return self

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None


class Conn:
    def __init__(self, answers):
        self.answers, self.log, self.events, self.keys = answers, [], [], set()
        self.commits = self.rollbacks = 0

    def cursor(self):
        return Cur(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def answer(self, sql, params):
        for const, fn in self.answers.items():
            if sql == const:
                return fn(params)
        if sql == reminders.SQL_ASKED:
            return ["n"], [(1 if params[0] in self.keys else 0,)]
        return [], []


# ----------------------------------------------------------------------------------- housekeeping
def test_housekeeping_fails_stuck_uploads_and_requeues_once():
    q = ("file_id", "file_code", "outlet_id", "upload_code", "sha256", "blob_path", "copy_of_file_id")
    conn = Conn({
        housekeeping.SQL_STUCK_RECEIVING: lambda p: (["file_id", "file_code"], [(4, "F-4")]),
        housekeeping.SQL_QUEUED_WITHOUT_RUN: lambda p: (list(q), [
            (9, "F-9", "outlet-01", "U-1", "a" * 64, "outlet-01/2026/12/F-9 x.pdf", None),
            (10, "F-10", "outlet-02", "U-2", "b" * 64, None, 9)]),
    })
    sent = []
    out = housekeeping.run(SETTINGS, conn, sent.append, 15)
    assert out == {"upload_failed": 1, "requeued": 1, "stuck_runs_released": 0}
    stuck_call = next(p for s, p in conn.log if s == housekeeping.SQL_STUCK_RECEIVING)
    assert stuck_call == (-15,)
    assert any(s == housekeeping.SQL_UPLOAD_FAILED and p[1] == 4 for s, p in conn.log)
    assert sent[0]["eventType"] == "uc3.FileReceived" and sent[0]["uc3"]["file_id"] == 9
    assert sent[0]["data"]["url"].endswith("/documents/outlet-01/2026/12/F-9%20x.pdf")
    assert conn.events == ["intake.upload_failed", "intake.requeued"]


def test_requeue_failure_is_not_fatal():
    conn = Conn({housekeeping.SQL_QUEUED_WITHOUT_RUN: lambda p: (
        ["file_id", "file_code", "blob_path"], [(1, "F-1", "a.pdf")])})

    def boom(_):
        raise ConnectionError("queue down")

    assert housekeeping.run(SETTINGS, conn, boom)["requeued"] == 0


def test_payment_run_stuck_in_preparing_is_released(monkeypatch):
    """A Payment Agent that stopped part-way left v3 'preparing' for days and hid Run now (27 Dec test)."""
    from uc3common.books import batches

    done = []
    monkeypatch.setattr(batches, "needs_attention", lambda c, vid, reason: done.append((vid, reason)))
    conn = Conn({housekeeping.SQL_STALE_PREPARING: lambda p: (["batch_version_id", "batch_code", "version_no"],
                                                                [(31, "B-2026-W52", 3)])})
    out = housekeeping.run(SETTINGS, conn, lambda m: None)
    assert out["stuck_runs_released"] == 1 and done[0][0] == 31 and "Run now" in done[0][1]
    call = next(p for s, p in conn.log if s == housekeeping.SQL_STALE_PREPARING)
    assert call == (-60, -60)


# ----------------------------------------------------------------------------------- payment clock
LATEST_COLS = ["batch_version_id", "batch_code", "version_no", "status", "submitted_at", "downloaded_at", "created_at"]
MONDAY_9 = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)   # Monday 10:00 UAE
TUESDAY = datetime(2026, 12, 22, 6, 0, tzinfo=timezone.utc)


def _clock(latest=None, this_week=0, hours=0, approvals=0, marked=(), approved_at=None):
    return {
        reminders.SQL_MARKED_PAID: lambda p: (["batch_version_id"], [(v,) for v in marked]),
        reminders.SQL_THIS_WEEK: lambda p: (["n"], [(this_week,)]),
        reminders.SQL_LATEST: lambda p: (LATEST_COLS, [latest] if latest else []),
        reminders.SQL_HOURS_SINCE: lambda p: (["h"], [(hours,)]),
        reminders.SQL_APPROVAL_COUNT: lambda p: (["n"], [(approvals,)]),
        reminders.SQL_APPROVED_AT: lambda p: (["t"], [(approved_at,)]),
    }


def _run(conn, now):
    pay, mails = [], []
    out = reminders.run(SETTINGS, conn, pay.append, lambda s, t, k, html=None: mails.append((s, k)), now=now)
    return out, pay, mails


def test_batch_code_is_iso_week():
    assert reminders.batch_code_for(MONDAY_9) == "B-2026-W52"
    assert reminders.batch_code_for(datetime(2027, 1, 1, tzinfo=timezone.utc)) == "B-2026-W53"


def test_weekly_trigger_monday_only_and_only_once():
    conn = Conn(_clock())
    out, pay, _ = _run(conn, MONDAY_9)
    assert pay == [{"trigger": "schedule", "requested_by": None}] and out["asked"] == ["schedule"]
    _, pay2, _ = _run(conn, MONDAY_9)          # second follow-up run 15 minutes later
    assert pay2 == []
    assert _run(Conn(_clock()), TUESDAY)[1] == []                                   # not Monday
    assert _run(Conn(_clock()), datetime(2026, 12, 21, 4, 0, tzinfo=timezone.utc))[1] == []   # before 09:00 UAE
    assert _run(Conn(_clock(this_week=1)), MONDAY_9)[1] == []                      # run already exists


def test_next_version_after_rejection_or_invalidation():
    for status, trig in (("rejected", "rejection"), ("invalidated", "invalidation")):
        conn = Conn(_clock(latest=(5, "B-2026-W52", 1, status, None, None, None)))
        _, pay, _ = _run(conn, TUESDAY)
        assert pay == [{"trigger": trig, "requested_by": None}]
        assert _run(conn, TUESDAY)[1] == []


def test_close_out_after_mark_paid(monkeypatch):
    from uc3common.books import payments

    posted = []
    monkeypatch.setattr(payments, "post_version", lambda conn, vid: posted.append(vid) or {"payments": 3})
    out, _, mails = _run(Conn(_clock(marked=(7,))), TUESDAY)
    assert posted == [7] and out["closed"] == 1 and mails[0][1] == "closed:7"


def test_approval_reminders_after_one_and_three_days():
    latest = (5, "B-2026-W52", 1, "pending_approval", datetime(2026, 12, 21), None, None)
    assert _run(Conn(_clock(latest=latest, hours=10)), TUESDAY)[2] == []
    _, _, mails = _run(Conn(_clock(latest=latest, hours=30, approvals=1)), TUESDAY)
    assert [k.split(":")[1] for _, k in mails] == ["approvers"] and "waiting for approval" in mails[0][0]
    _, _, mails = _run(Conn(_clock(latest=latest, hours=80)), TUESDAY)
    assert [k.split(":")[1] for _, k in mails] == ["approvers", "owner"]


def test_download_and_mark_paid_reminders():
    approved = (5, "B-2026-W52", 1, "approved", datetime(2026, 12, 21), None, None)
    assert _run(Conn(_clock(latest=approved, hours=30, approved_at=None)), TUESDAY)[2] == []
    _, _, mails = _run(Conn(_clock(latest=approved, hours=30, approved_at=datetime(2026, 12, 21))), TUESDAY)
    assert [k.split(":")[1] for _, k in mails] == ["download"]
    downloaded = (5, "B-2026-W52", 1, "approved", datetime(2026, 12, 21), datetime(2026, 12, 21), None)
    _, _, mails = _run(Conn(_clock(latest=downloaded, hours=50)), TUESDAY)
    assert [k.split(":")[1] for _, k in mails] == ["mark_paid"]
    # the dedupe key carries the day: at most one of each reminder per day
    assert mails[0][1].endswith(":2026-12-22")


def test_main_flags():
    from uc3jobs.__main__ import parse

    assert parse(["invoice-agent"]) == ("invoice-agent", None, False)
    assert parse(["invoice-agent", "--watch"]) == ("invoice-agent", 10.0, False)
    assert parse(["payment-agent", "--watch", "30"]) == ("payment-agent", 30.0, False)
    assert parse(["payment-agent", "--now"]) == ("payment-agent", None, True)
    assert parse(["followup", "--every", "15"]) == ("followup", 900.0, False)
    assert parse(["followup", "--watch"]) is None
    assert parse(["invoice-agent", "--now"]) is None
    assert parse(["nothing"]) is None


@pytest.fixture(autouse=True, scope="module")
def _cleanup():
    yield
    for p in (ROOT / "services" / "worker", ROOT / "services" / "common"):
        if str(p) in sys.path:
            sys.path.remove(str(p))


def test_review_actions_come_from_flags_json():
    """Regression: allowed actions are read from flags.json 'actions' (not only 'accept')."""
    from uc3common.books import reviews

    assert "fix_fields" in reviews.allowed_actions("TOTAL_MISMATCH")
    assert reviews.allowed_actions("UNKNOWN_SUPPLIER") == ["request_new_supplier", "reject_document"]
    assert reviews.allowed_actions("TERMS_CONFIRM") == ["choose_terms_reading", "accept"]
    every = {a for f in reviews.flags().values() for a in f["actions"]}
    assert every <= set(reviews.USER_ACTIONS) | {"accept", "hold", "retry", "choose_terms_reading", "confirm_bank_details"}
