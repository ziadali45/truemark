"""The reports facade re-exports the split modules' public names."""

from truemark import (
    reports,
    reports_aging,
    reports_forecast,
    reports_people,
    reports_registers,
    reports_revenue,
    reports_summary,
)

MODULES = (
    reports_aging,
    reports_forecast,
    reports_people,
    reports_registers,
    reports_revenue,
    reports_summary,
)

EXPECTED = {
    "lab_summary",
    "revenue_by_customer",
    "revenue_by_period",
    "technician_performance",
    "customer_activity",
    "invoice_aging",
    "nonconformance_aging",
    "standard_usage",
    "due_forecast",
    "instrument_history",
    "job_timeline",
    "certificate_register",
    "invoice_register",
    "promised_forecast",
}


def test_facade_names_are_the_module_objects() -> None:
    for name in EXPECTED:
        owners = [module for module in MODULES if hasattr(module, name)]
        assert len(owners) == 1, name
        assert getattr(reports, name) is getattr(owners[0], name)
