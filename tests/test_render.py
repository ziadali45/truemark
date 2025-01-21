import json
from datetime import date
from decimal import Decimal

from truemark.render import render_fields, render_json, render_table, to_jsonable
from truemark.specs import Customer, Decision


def test_to_jsonable_converts_domain_types() -> None:
    customer = Customer(id=1, code="ACME", name="Acme", email="", active=True)
    assert to_jsonable(customer) == {
        "id": 1,
        "code": "ACME",
        "name": "Acme",
        "email": "",
        "active": True,
        "address": "",
        "credit_limit_cents": None,
        "payment_terms_days": 30,
    }
    assert to_jsonable(Decimal("10.500")) == "10.5"
    assert to_jsonable(Decimal("0.00")) == "0"
    assert to_jsonable(date(2026, 12, 25)) == "2026-12-25"
    assert to_jsonable(Decision.PASS) == "pass"


def test_render_json_is_parseable_and_sorted() -> None:
    payload = {"b": Decimal("1.5"), "a": [Decision.FAIL]}
    assert json.loads(render_json(payload)) == {"a": ["fail"], "b": "1.5"}


def test_render_fields_and_table() -> None:
    customer = Customer(id=2, code="BETA", name="Beta", email="b@example.com", active=False)
    text = render_fields(customer)
    assert "code: BETA" in text
    assert "active: no" in text
    table = render_table([customer], ["id", "code", "active"])
    lines = table.splitlines()
    assert lines[0].startswith("id")
    assert "BETA" in lines[2]
    assert render_table([], ["id"]) == "(none)"


def test_missing_values_render_as_dash() -> None:
    text = render_fields({"email": "", "promised_on": None, "active": True})
    assert "email: -" in text
    assert "promised_on: -" in text
    assert "active: yes" in text
    table = render_table([{"id": 1, "next_due_on": None}], ["id", "next_due_on"])
    assert table.splitlines()[2].strip().endswith("-")
