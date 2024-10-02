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
    assert "active: False" in text
    table = render_table([customer], ["id", "code", "active"])
    lines = table.splitlines()
    assert lines[0].startswith("id")
    assert "BETA" in lines[2]
    assert render_table([], ["id"]) == "(none)"
