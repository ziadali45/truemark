import sqlite3
from pathlib import Path

from helpers import make_customer
from truemark.backup import restore_backup, verify_backup
from truemark.instruments import create_instrument, get_instrument
from truemark.schema import MIGRATIONS
from truemark.store import Store


def test_instrument_type_round_trips() -> None:
    with Store.open(":memory:") as store:
        customer = make_customer(store)
        instrument = create_instrument(
            store,
            actor="alice",
            customer_id=customer.id,
            code="CAL-1",
            description="Digital caliper",
            serial="SN-1",
            interval_months=12,
            instrument_type="caliper",
        )
        assert get_instrument(store, instrument.id).instrument_type == "caliper"


def test_older_schema_backup_verifies_and_restores(tmp_path: Path) -> None:
    old = tmp_path / "old.db"
    with Store.open(old, create=True) as store:
        make_customer(store)
    conn = sqlite3.connect(str(old))
    newer = (  # noqa: SIM905 - compact table list, order matters for FK drops
        "data_quality_suppressions data_quality_findings data_quality_runs "
        "data_quality_rules capacity_whatifs "
        "document_revision_sections training_plan_items training_plans "
        "payment_plan_installments invoice_payment_plans "
        "onboarding_steps customer_onboardings readiness_items audit_readiness "
        "intercomparison_results intercomparisons "
        "budget_improvement_updates budget_improvements "
        "public_lookup_resets public_lookup_attempts competency_renewal_bookings "
        "move_suggestion_lines move_suggestion_runs "
        "backup_drill_results backup_verification_schedules "
        "uncertainty_observations uncertainty_studies "
        "transfer_charges transfer_price_rules "
        "invoice_disputes disposition_lines disposition_executions finding_escalations "
        "replacement_plans rebalance_moves sla_forecast_lines sla_forecast_runs "
        "outlier_reviews measurement_replicates "
        "audit_programme_links customer_credit_holds promise_renegotiations "
        "escalation_application_items escalation_applications escalation_clauses "
        "subcontractor_audits validation_results validation_criteria method_validations "
        "complaint_classifications certificate_signatures pt_participants "
        "instrument_criticality "
        "audit_programme_entries invoice_promises asset_write_offs "
        "asset_depreciation_policies recall_parties recall_cases "
        "uncertainty_cross_checks archive_restore_drills document_approval_steps "
        "document_approval_chains capa_effectiveness objective_measurements "
        "quality_objectives handover_items shift_handovers instrument_loans "
        "portal_exports entry_rules job_checklist_signoffs job_checklists "
        "checklist_steps checklist_templates error_events "
        "asset_discrepancy_resolutions customer_declared_assets "
        "customer_asset_snapshots consumable_movements consumable_items "
        "audit_export_batches capacity_run_weeks capacity_runs capacity_scenarios "
        "invoice_tax_determinations customer_tax_profiles tax_rate_periods "
        "tax_jurisdictions env_alarm_events env_alarm_rules check_quarantines "
        "check_results check_plans oot_actions oot_assessments oot_cases "
        "data_review_findings job_data_reviews budget_template_applications "
        "budget_template_components budget_templates "
        "price_list_items price_lists technician_leave lab_holidays "
        "demand_forecast_lines demand_forecasts job_batch_items job_batches "
        "verification_checks verification_codes archive_batches legal_holds "
        "retention_policies supplier_approvals supplier_evaluations "
        "complaint_events complaints sla_credits sla_terms scope_assessments "
        "accreditation_scopes asset_events equipment_assets interval_reviews"
    ).split()
    for table in (
        *newer,
        "customer_feedback",
        "risks",
        "subcontract_orders",
        "subcontractors",
        "exchange_rates",
        "procedure_revisions",
        "report_snapshots",
        "notifications",
        "notification_batches",
        "procedure_authorizations",
        "training_records",
        "technician_certifications",
        "document_revisions",
        "controlled_documents",
        "capa_actions",
        "audit_findings",
        "internal_audits",
        "pt_results",
        "pt_rounds",
        "branch_transfers",
        "branches",
    ):
        conn.execute(f"DROP TABLE {table}")
    for index in ("technicians_branch_idx", "standards_branch_idx", "jobs_branch_idx"):
        conn.execute(f"DROP INDEX {index}")
    conn.execute("ALTER TABLE invoices DROP COLUMN currency")
    conn.execute("ALTER TABLE technicians DROP COLUMN branch_id")
    conn.execute("ALTER TABLE reference_standards DROP COLUMN branch_id")
    conn.execute("ALTER TABLE calibration_jobs DROP COLUMN branch_id")
    conn.execute("DROP TABLE standard_findings")
    conn.execute("DROP TABLE custody_events")
    conn.execute("ALTER TABLE customers DROP COLUMN address")
    conn.execute("DROP TABLE quote_lines")
    conn.execute("DROP TABLE quotations")
    conn.execute("ALTER TABLE procedures DROP COLUMN price_cents")
    conn.execute("DROP TABLE credit_notes")
    conn.execute("DROP TABLE payments")
    conn.execute("DROP TABLE environment_readings")
    conn.execute("DROP TABLE actors")
    conn.execute("DROP TABLE lab_settings")
    conn.execute("DROP TABLE contract_items")
    conn.execute("DROP TABLE service_contracts")
    conn.execute("DROP TABLE invoice_reminders")
    conn.execute("ALTER TABLE invoices DROP COLUMN tax_rate_pct")
    conn.execute("ALTER TABLE invoices DROP COLUMN tax_cents")
    conn.execute("ALTER TABLE procedures DROP COLUMN estimated_minutes")
    conn.execute("ALTER TABLE technicians DROP COLUMN weekly_capacity_minutes")
    conn.execute("ALTER TABLE invoices DROP COLUMN due_on")
    conn.execute("ALTER TABLE customers DROP COLUMN credit_limit_cents")
    conn.execute("ALTER TABLE customers DROP COLUMN payment_terms_days")
    conn.execute("DROP TABLE technician_competencies")
    conn.execute("DROP TABLE standard_orders")
    conn.execute("DROP INDEX invoices_customer_status_idx")
    conn.execute("DROP INDEX jobs_technician_status_idx")
    conn.execute("DROP INDEX certificates_job_status_idx")
    conn.execute("DROP INDEX certificates_current_job_idx")
    conn.execute("DROP INDEX certificates_supersedes_idx")
    conn.execute("DROP INDEX certificates_status_issued_idx")
    conn.execute("ALTER TABLE certificates DROP COLUMN reissue_kind")
    conn.execute("ALTER TABLE certificates DROP COLUMN superseded_on")
    conn.execute("ALTER TABLE measurement_points DROP COLUMN parameter")
    for column in ("supersedes_id", "amendment_reason", "status"):
        conn.execute(f"ALTER TABLE certificates DROP COLUMN {column}")
    conn.execute("DROP TABLE certificate_budget_components")
    conn.execute("DROP TABLE uncertainty_components")
    conn.execute("DROP TABLE procedure_points")
    conn.execute("DROP TABLE procedures")
    conn.execute("ALTER TABLE instruments DROP COLUMN instrument_type")
    conn.execute("ALTER TABLE calibration_jobs DROP COLUMN procedure_id")
    conn.execute("ALTER TABLE calibration_jobs DROP COLUMN decision_rule")
    for column in (
        "decision_rule",
        "combined_uncertainty",
        "expanded_uncertainty",
        "coverage_factor",
        "uncertainty_unit",
    ):
        conn.execute(f"ALTER TABLE certificates DROP COLUMN {column}")
    conn.execute("DROP INDEX standards_parent_idx")
    conn.execute("ALTER TABLE reference_standards DROP COLUMN parent_standard_id")
    conn.execute("DELETE FROM schema_migrations WHERE version > 10")
    conn.commit()
    conn.close()
    assert verify_backup(old).schema_version == 10
    target = tmp_path / "restored.db"
    info = restore_backup(old, target, actor="alice")
    assert info.schema_version == len(MIGRATIONS)  # migrated forward on open
    with Store.open(target) as store:
        assert store.schema_version() == len(MIGRATIONS)
