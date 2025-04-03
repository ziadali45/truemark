"""Management review pack.

ISO/IEC 17025 management review inputs in one place: quality
objectives status, audit and CAPA position, proficiency
testing outcomes, customer feedback proxies (overdue jobs,
notification acknowledgements), risks, resources and SLA.
"""

from typing import Any

from truemark.dates import parse_date
from truemark.retention import retention_report
from truemark.risks import overdue_reviews, risk_summary
from truemark.sla import breach_forecast, sla_summary
from truemark.snapshots import list_snapshots, snapshot_payload
from truemark.store import Store


def _count(store: Store, sql: str, params: tuple[object, ...] = ()) -> int:
    row = store.query_one(sql, params)
    return int(row["n"]) if row is not None else 0


def management_review(store: Store, *, as_of: str) -> dict[str, Any]:
    day = parse_date("as_of", as_of)
    iso = day.isoformat()
    year_start = f"{day.year}-01-01"
    sla = sla_summary(store, since=year_start, until=iso)
    forecast = breach_forecast(store, as_of=iso)
    snapshots = list_snapshots(store, limit=3)
    return {
        "as_of": iso,
        "quality": {
            "open_major_findings": _count(
                store,
                "SELECT COUNT(*) AS n FROM audit_findings"
                " WHERE status = 'open' AND severity = 'major'",
            ),
            "overdue_capa": _count(
                store,
                "SELECT COUNT(*) AS n FROM capa_actions"
                " WHERE status IN ('open', 'done') AND due_on < ?",
                (iso,),
            ),
            "open_nonconformances": _count(
                store, "SELECT COUNT(*) AS n FROM nonconformances WHERE status = 'open'"
            ),
            "documents_review_overdue": _count(
                store,
                "SELECT COUNT(*) AS n FROM document_revisions"
                " WHERE status = 'approved' AND next_review_on < ?",
                (iso,),
            ),
        },
        "proficiency": {
            "rounds_closed": _count(
                store, "SELECT COUNT(*) AS n FROM pt_rounds WHERE status = 'closed'"
            ),
            "unsatisfactory_results": _count(
                store,
                "SELECT COUNT(*) AS n FROM pt_results WHERE is_own_lab = 1"
                " AND corrective_action = ''",
            ),
        },
        "operations": {
            "sla_on_time_percent": sla.on_time_percent,
            "sla_completed_jobs": sla.completed_jobs,
            "breached_open_jobs": sum(1 for item in forecast if item.risk == "breached"),
            "critical_open_jobs": sum(1 for item in forecast if item.risk == "critical"),
            "subcontract_overdue": _count(
                store,
                "SELECT COUNT(*) AS n FROM subcontract_orders"
                " WHERE status = 'sent' AND promised_on < ?",
                (iso,),
            ),
        },
        "people": {
            "certifications_lapsed": _count(
                store,
                "SELECT COUNT(*) AS n FROM technician_certifications"
                " WHERE status = 'active' AND expires_on < ?",
                (iso,),
            ),
            "authorizations_lapsed": _count(
                store,
                "SELECT COUNT(*) AS n FROM procedure_authorizations"
                " WHERE status = 'active' AND expires_on < ?",
                (iso,),
            ),
        },
        "risks": {
            **risk_summary(store),
            "overdue_reviews": len(overdue_reviews(store, as_of=iso)),
        },
        "retention_eligible": {
            bucket.record_type: bucket.eligible_for_archive
            for bucket in retention_report(store, as_of=iso)
        },
        "recent_snapshots": [
            {
                "code": snap.code,
                "kind": snap.kind,
                "as_of": snap.as_of.isoformat(),
                "payload": snapshot_payload(snap),
            }
            for snap in snapshots
        ],
    }


def render_review_markdown(review: dict[str, Any]) -> str:
    lines = [f"# Management review pack — {review['as_of']}", ""]
    for section in ("quality", "proficiency", "operations", "people", "risks"):
        lines.append(f"## {section.title()}")
        lines.append("")
        for key, value in review[section].items():
            lines.append(f"- {key.replace('_', ' ')}: {value}")
        lines.append("")
    lines.append("## Retention eligible for archive")
    lines.append("")
    for record_type, eligible in review["retention_eligible"].items():
        lines.append(f"- {record_type}: {eligible}")
    lines.append("")
    lines.append("## Recent snapshots")
    lines.append("")
    for snap in review["recent_snapshots"]:
        lines.append(f"- {snap['code']} ({snap['kind']}, {snap['as_of']})")
    return "\n".join(lines) + "\n"
