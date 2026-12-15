"""The 20-table database (release 0.4.0): exact table list, seeds that match the columns,
seed data that respects the constraints, and no code left pointing at the old 40 tables."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS = sorted((ROOT / "db" / "migrations").glob("V*.sql"))
SEEDS = sorted((ROOT / "db" / "seed").glob("S*.sql"))

EXPECTED = {
    "core.outlets", "core.users", "core.settings",
    "accounting.suppliers", "accounting.supplier_aliases",
    "intake.files", "intake.documents",
    "accounting.invoices", "accounting.invoice_lines", "accounting.statement_lines",
    "accounting.payments", "accounting.allocations",
    "stock.goods_received_lines",
    "workflow.review_items", "workflow.batch_versions", "workflow.batch_lines", "workflow.approvals",
    "agent.agent_runs", "agent.agent_calls",
    "audit.audit_events",
}
OLD_TABLES = [
    "accounting.company", "accounting.creditors", "accounting.creditor_aliases", "accounting.creditor_bank_accounts",
    "accounting.ap_documents", "accounting.payment_allocations", "accounting.credit_allocations",
    "auth.users", "auth.login_attempts", "settings.app_settings", "intake.uploads", "intake.upload_items",
    "intake.document_segments", "stock.goods_received ", "agent.runs", "agent.checkpoints",
    "workflow.batches", "workflow.batch_version_authors", "workflow.recon_differences", "workflow.notifications",
    "audit.events", "audit.model_calls", "audit.tool_calls",
]


def _sql():
    return "\n".join(p.read_text(encoding="utf-8") for p in MIGRATIONS)


def _tables():
    out = {}
    for m in re.finditer(r"CREATE TABLE ([a-z_]+\.[a-z_]+) \((.*?)\n\);", _sql(), re.S):
        cols = set()
        for line in m.group(2).splitlines():
            c = re.match(r"\s+([a-z_0-9]+)\s+(?!KEY)", line)
            if c and c.group(1) != "constraint" and not line.strip().upper().startswith("CONSTRAINT"):
                cols.add(c.group(1))
        out[m.group(1)] = cols
    return out


def test_exactly_the_20_tables():
    assert set(_tables()) == EXPECTED
    assert len(EXPECTED) == 20


def test_seed_inserts_match_columns():
    tables = _tables()
    seen = 0
    for path in SEEDS:
        for m in re.finditer(r"INSERT INTO ([a-z_]+\.[a-z_]+) \(([^)]*)\) VALUES", path.read_text(encoding="utf-8")):
            table, cols = m.group(1), [c.strip() for c in m.group(2).split(",")]
            assert table in tables, (path.name, table)
            missing = set(cols) - tables[table]
            assert not missing, (path.name, table, missing)
            seen += 1
    assert seen >= 9


def test_seed_counts():
    s1 = (ROOT / "db" / "seed" / "S001__master_data.sql").read_text(encoding="utf-8")
    assert len(re.findall(r"^\(N'CR-\d{3}', N'", s1.split("INSERT INTO accounting.suppliers")[1].split(";")[0], re.M)) == 25
    assert len(re.findall(r"^\(N'outlet-0\d'", s1, re.M)) == 6
    s2 = (ROOT / "db" / "seed" / "S002__history.sql").read_text(encoding="utf-8")
    invoices = sum(len(re.findall(r"^\(\d+, NULL, N'outlet", b, re.M)) for b in s2.split("INSERT INTO accounting.invoices")[1:])
    assert invoices == 222
    grns = set(re.findall(r"^\(N'(GRN-[A-Z]{3}-\d{5})', \d+, N'outlet", s2, re.M))
    assert len(grns) == 369


def test_money_rules_are_in_the_database():
    sql = _sql()
    for name in ["UX_invoices_live_number", "UX_invoices_one_per_document", "CK_invoices_settled",
                 "CK_invoices_batch_link", "CK_versions_total_limit", "UX_versions_one_live",
                 "UX_lines_pay_once", "FK_approvals_version_file", "FK_approvals_user_role", "CK_approvals_role",
                 "UX_approvals_slot", "UQ_approvals_one_per_user", "FK_versions_paid_by", "CK_versions_paid_role",
                 "CK_alloc_one_source", "UX_files_one_original_per_hash", "UX_files_outlet_hash",
                 "UQ_supplier_aliases_alias", "UX_audit_dedupe", "TR_batch_versions_rules", "TR_approvals_only_pending"]:
        assert name in sql, name


def test_no_code_uses_the_old_tables():
    files = [p for d in ("services", "scripts", "tools") for p in (ROOT / d).rglob("*")
             if p.suffix in (".py", ".sh") and p.name != "reset-db.sh"]
    files += SEEDS + MIGRATIONS
    for p in files:
        text = p.read_text(encoding="utf-8")
        for old in OLD_TABLES:
            assert old not in text, (str(p.relative_to(ROOT)), old)


def test_append_only_grants():
    migrate = (ROOT / "scripts" / "migrate.sh").read_text(encoding="utf-8")
    assert "DENY UPDATE, DELETE ON SCHEMA::audit" in migrate
    assert "DENY UPDATE, DELETE ON OBJECT::workflow.approvals" in migrate


def test_reset_script_only_touches_app_schemas_and_asks_first():
    reset = (ROOT / "scripts" / "reset-db.sh").read_text(encoding="utf-8")
    assert "read -r answer" in reset and '[ "$answer" = "$DB" ]' in reset
    schemas = re.search(r'APP_SCHEMAS="([^"]+)"', reset).group(1)
    assert "'dbo'" not in schemas
    created = set(re.findall(r"CREATE SCHEMA ([a-z_]+)'", _sql()))
    assert created <= set(re.findall(r"'([a-z_]+)'", schemas))
