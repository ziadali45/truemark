"""The reports facade re-exports the split modules' public names."""

import importlib

from truemark import reports

_MODULE_NAMES = ["aging", "forecast", "people", "registers", "revenue", "summary"]
MODULES = tuple(importlib.import_module(f"truemark.reports_{name}") for name in _MODULE_NAMES)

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
