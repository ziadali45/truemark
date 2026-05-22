"""The starter data-quality rule pack.

A fresh register has no rules, and an empty evaluation is
refused, so the first run needs something to measure. The
pack binds the catalogue checks a calibration laboratory
usually wants from day one, at severities that match how
much each defect hurts: overdue calibration and overdue
invoices are high, missing contact details are low.
Installing is idempotent — rules already present, by code
or by binding, are skipped and counted, never duplicated
or overwritten, so a tuned register keeps its tuning.
"""

from typing import NamedTuple

from truemark import data_quality as dq
from truemark.store import Store


class PackEntry(NamedTuple):
    code: str
    entity_kind: str
    check_kind: str
    severity: str
    threshold_days: int
    note: str


class PackResult(NamedTuple):
    created: int
    skipped: int
    rule_codes: tuple[str, ...]


DEFAULT_RULES: tuple[PackEntry, ...] = (
    PackEntry("DQ-CUST-EMAIL", "customer", "missing_email", "low", 0, "invoices need a recipient"),
    PackEntry(
        "DQ-CUST-ADDR", "customer", "missing_address", "low", 0, "certificates need an address"
    ),
    PackEntry("DQ-INST-OVERDUE", "instrument", "overdue_calibration", "high", 0, "past due date"),
    PackEntry("DQ-INST-NEVER", "instrument", "never_calibrated", "medium", 0, "no calibration yet"),
    PackEntry("DQ-JOB-STALE", "job", "stale_open", "medium", 30, "open too long"),
    PackEntry("DQ-JOB-UNASSIGNED", "job", "unassigned_open", "medium", 7, "nobody owns it"),
    PackEntry("DQ-JOB-PROMISED", "job", "past_promised", "high", 0, "promise already broken"),
    PackEntry("DQ-INV-OVERDUE", "invoice", "overdue_unpaid", "high", 0, "money outstanding"),
    PackEntry(
        "DQ-STD-EXPIRED", "standard", "expired_active", "critical", 0, "traceability at risk"
    ),
    PackEntry("DQ-STD-EXPIRING", "standard", "expiring_soon", "medium", 60, "renewal window"),
    PackEntry("DQ-TECH-EMAIL", "technician", "missing_email", "low", 0, "alerts need a recipient"),
)


def install_default_rules(store: Store, *, actor: str, on: str | None = None) -> PackResult:
    """Create every pack rule that is not already present."""
    existing = dq.list_rules(store)
    codes = {rule.code for rule in existing}
    bindings = {
        (rule.entity_kind, rule.check_kind, rule.threshold_days, rule.severity) for rule in existing
    }
    created: list[str] = []
    skipped = 0
    for entry in DEFAULT_RULES:
        binding = (entry.entity_kind, entry.check_kind, entry.threshold_days, entry.severity)
        if entry.code in codes or binding in bindings:
            skipped += 1
            continue
        dq.create_rule(
            store,
            actor=actor,
            code=entry.code,
            entity_kind=entry.entity_kind,
            check_kind=entry.check_kind,
            severity=entry.severity,
            threshold_days=entry.threshold_days,
            created_on=on,
            note=entry.note,
        )
        created.append(entry.code)
    return PackResult(created=len(created), skipped=skipped, rule_codes=tuple(created))
