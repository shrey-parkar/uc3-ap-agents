"""agent.agent_calls.outcome is VARCHAR(12) with CHECK (ok, retry, invalid_json, throttled, refused, error).
Notes such as self_check_failed must never reach the column as they are (0.8.1 bug: the payment run failed
with 'String or binary data would be truncated ... column outcome')."""
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("services/common", "services/worker"):
    sys.path.insert(0, str(ROOT / p))

from uc3jobs import audit  # noqa: E402
ALLOWED = re.search(r"CK_calls_outcome CHECK \(outcome IN \(([^)]*)\)\)",
                    (ROOT / "db/migrations/V007__agent.sql").read_text()).group(1)
ALLOWED = {v.strip(" '") for v in ALLOWED.split(",")}


class Cur:
    def __init__(self):
        self.calls = []

    def execute(self, sql, *args):
        self.calls.append((sql, args))
        return self


class Conn:
    def __init__(self):
        self.cur = Cur()

    def cursor(self):
        return self.cur

    def commit(self):
        pass


def test_code_list_matches_the_database_check():
    assert set(audit.CALL_OUTCOMES) == ALLOWED


def test_every_outcome_the_agents_write_is_stored_as_an_allowed_value():
    src = (ROOT / "services/worker/uc3jobs/ai.py").read_text()
    written = set(re.findall(r'log_model\([^)]*"([a-z_]+)"\)', src)) | set(re.findall(r'"(self_check_[a-z_]+)"', src))
    assert {"self_check_failed", "self_check_fixed", "self_check_failed_again", "filled_missing"} <= written
    for outcome in written:
        stored, note = audit.call_outcome(outcome)
        assert stored in ALLOWED and len(stored) <= 12, outcome


def test_model_call_keeps_the_note_in_output_json():
    conn = Conn()
    audit.model_call(conn, 1, "due_dates_and_reconcile", "gpt-5-mini", 0, 0, 0, Decimal("0"), 0, "self_check_failed")
    sql, args = conn.cur.calls[0]
    assert args[-1] == "retry"
    assert json.loads(args[4]) == {"note": "self_check_failed"}


def test_unknown_outcome_becomes_error_not_a_crash():
    conn = Conn()
    audit.tool_call(conn, 1, "n", "calc", {"a": 1}, {"result": 2}, 5, "something_new")
    sql, args = conn.cur.calls[0]
    assert args[-1] == "error"
    assert json.loads(args[4])["note"] == "something_new"
