-- Read-only queries for checking what the agents did (VS Code "SQL Server (mssql)" extension or the
-- portal Query editor). Nothing here changes data.

-- 1. The newest uploads and where they are
SELECT TOP 20 f.file_code, f.outlet_id, f.original_name, f.gate_status, f.processing_status, f.status_reason, f.created_at
FROM intake.files f ORDER BY f.file_id DESC;

-- 2. Documents found in those files, and what happened to each
SELECT TOP 50 d.document_code, f.file_code, d.page_from, d.page_to, d.category, d.status, d.status_reason, d.min_confidence
FROM intake.documents d JOIN intake.files f ON f.file_id = d.file_id ORDER BY d.document_id DESC;

-- 3. Invoices booked by the Invoice Agent
SELECT TOP 50 i.invoice_id, i.outlet_id, i.supplier_id, i.invoice_number, i.invoice_date, i.due_date, i.total, i.status
FROM accounting.invoices i ORDER BY i.invoice_id DESC;

-- 4. The review queue
SELECT r.review_id, r.flag_code, r.severity, r.blocks_payment, r.reason_text, r.created_at
FROM workflow.review_items r WHERE r.status = 'open' ORDER BY r.created_at DESC;

-- 5. Payment runs and their lines
SELECT v.batch_version_id, v.batch_code, v.version_no, v.status, v.total_amount, v.pay_line_count, v.created_at
FROM workflow.batch_versions v ORDER BY v.created_at DESC;
-- SELECT l.* FROM workflow.batch_lines l WHERE l.batch_version_id = <id> ORDER BY l.line_type, l.supplier_id;

-- 6. Agent runs, cost and errors (today)
SELECT r.run_id, r.agent, r.trigger_kind, r.status, r.tokens_in, r.tokens_out, r.di_pages, r.cost_inr, r.error_text, r.started_at
FROM agent.agent_runs r WHERE r.started_at >= CAST(SYSUTCDATETIME() AS date) ORDER BY r.run_id DESC;

-- 7. Model and tool calls of one run
-- SELECT c.kind, c.name, c.node_name, c.cost_inr, c.latency_ms, c.outcome FROM agent.agent_calls c WHERE c.run_id = <id> ORDER BY c.call_id;

-- 8. Spend today against the daily cap
SELECT SUM(r.cost_inr) AS spent_today_inr FROM agent.agent_runs r WHERE r.started_at >= CAST(SYSUTCDATETIME() AS date);

-- 9. Audit trail (last 50 events)
SELECT TOP 50 a.occurred_at, a.actor_type, a.actor_id, a.action, a.entity, a.entity_id, a.outcome
FROM audit.audit_events a ORDER BY a.event_id DESC;
