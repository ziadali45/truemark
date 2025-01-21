"""Contract and competency exports."""

from helpers import ACTOR, make_customer, make_technician
from truemark.competencies import record_competency
from truemark.contracts import create_contract
from truemark.export_more import export_competencies, export_contracts, export_reminders
from truemark.store import Store


def test_export_contracts_and_competencies(store: Store) -> None:
    customer = make_customer(store, code="CUST-E1")
    create_contract(
        store,
        actor=ACTOR,
        code="CON-E1",
        customer_id=customer.id,
        title="annual",
        starts_on="2026-01-01",
        ends_on="2026-12-31",
    )
    technician = make_technician(store, code="TECH-E1")
    fields = {
        "actor": ACTOR,
        "technician_id": technician.id,
        "instrument_type": "caliper",
        "level": 3,
        "assessed_on": "2026-01-01",
        "expires_on": "2027-01-01",
    }
    record_competency(store, **fields)
    contracts = export_contracts(store, file_format="json")
    assert contracts.rows == 1
    assert contracts.data[0]["code"] == "CON-E1"
    assert contracts.data[0]["customer_code"] == "CUST-E1"
    competencies = export_competencies(store, file_format="json")
    assert competencies.rows == 1
    assert competencies.data[0]["technician_code"] == "TECH-E1"
    assert competencies.data[0]["level"] == 3
    reminders = export_reminders(store, file_format="json")
    assert reminders.rows == 0
    assert reminders.data == ()
