"""Working data-quality findings: claim, resolve, or waive.

A finding is evidence from one run; closing it records who
decided and why, and a closed finding cannot be reopened.
"""

from datetime import date

from truemark import records, validation
from truemark.data_quality import (
    FINDING_COLUMNS,
    FINDING_STATUSES,
    SEVERITIES,
    DataQualityFinding,
    get_run,
)
from truemark.dates import parse_date
from truemark.errors import BlockedError, ConflictError, ValidationError
from truemark.store import Store


def get_finding(store: Store, finding_id: int) -> DataQualityFinding:
    head = (store, DataQualityFinding, "data_quality_findings", FINDING_COLUMNS)
    return records.get_record(*head, finding_id, "data quality finding")


def run_findings(
    store: Store,
    run_id: int,
    *,
    status: str | None = None,
    severity: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[DataQualityFinding]:
    """Findings of one run, worst severity and oldest age first."""
    get_run(store, run_id)
    if status is not None:
        records.validate_status("data quality finding", status, FINDING_STATUSES)
    level = None
    if severity is not None:
        level = validation.require_choice("severity", severity.strip().lower(), SEVERITIES)
    filters = [("run_id", run_id), ("status", status), ("severity", level)]
    where, params = records.where_clause(filters)
    order = (
        "CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1"
        " WHEN 'medium' THEN 2 ELSE 3 END, age_days DESC, entity_code"
    )
    sql = f"SELECT {FINDING_COLUMNS} FROM data_quality_findings{where} ORDER BY {order}"
    return records.list_page(store, DataQualityFinding, sql, params, page=(limit, offset))


def _transition(
    store: Store, *, actor: str, finding_id: int, status: str, on: str | None, note: str
) -> DataQualityFinding:
    """Shared acknowledge/resolve/waive transition with its guard."""
    day = parse_date("on", on) if on else date.today()
    reason = validation.require_text("note", note, max_length=500)
    with store.mutation(actor) as actor:
        finding = get_finding(store, finding_id)
        if finding.status in ("resolved", "waived"):
            raise BlockedError(
                f"finding {finding.id} is already {finding.status}; "
                "a closed finding is evidence, not a task"
            )
        if status == "acknowledged" and finding.status == "acknowledged":
            raise ConflictError(f"finding {finding.id} is already acknowledged")
        if day < get_run(store, finding.run_id).run_on:
            raise ValidationError("on must not precede the run date")
        closed_on = None if status == "acknowledged" else day.isoformat()
        fields: dict[str, object] = dict(
            status=status, resolution_note=reason, resolved_by=actor, resolved_on=closed_on
        )
        records.update_fields(store, "data_quality_findings", finding_id, fields)
        detail = f"{finding.entity_kind} {finding.entity_code}: {reason}"
        audit = (store, actor, f"data_quality_finding.{status}", "data_quality_finding")
        records.audit_change(*audit, finding_id, detail)
    return get_finding(store, finding_id)


def acknowledge_finding(
    store: Store, *, actor: str, finding_id: int, on: str | None = None, note: str
) -> DataQualityFinding:
    return _transition(
        store, actor=actor, finding_id=finding_id, status="acknowledged", on=on, note=note
    )


def resolve_finding(
    store: Store, *, actor: str, finding_id: int, on: str | None = None, note: str
) -> DataQualityFinding:
    return _transition(
        store, actor=actor, finding_id=finding_id, status="resolved", on=on, note=note
    )


def waive_finding(
    store: Store, *, actor: str, finding_id: int, on: str | None = None, note: str
) -> DataQualityFinding:
    return _transition(store, actor=actor, finding_id=finding_id, status="waived", on=on, note=note)
