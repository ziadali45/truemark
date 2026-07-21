"""Producer specs are parsed and signature-checked at registration."""

import argparse
from typing import Any

import pytest

from truemark.cli_common import producer
from truemark.cli_producer import parse_producer_spec
from truemark.store import Store


def _record(
    store: Store, *, actor: str, amount_cents: int, note: str, active: bool
) -> dict[str, Any]:
    return {"actor": actor, "amount_cents": amount_cents, "note": note, "active": active}


def test_producer_converts_money_and_applies_constant() -> None:
    produce = producer(_record, "actor amount_cents:amount$ note? active=false")
    args = argparse.Namespace(actor="sam", amount="12.34", note=None)
    with Store.open(":memory:") as store:
        result = produce(store, args)
    assert result == {"actor": "sam", "amount_cents": 1234, "note": "", "active": False}


def test_parse_producer_spec_reads_rename_convert_and_fallback() -> None:
    tokens = parse_producer_spec("scenario_id:id extra#~0 source~recorded")
    assert tokens[0].attr == "id"
    assert tokens[1].convert == "#" and tokens[1].fallback == "0"
    assert tokens[2].fallback == "recorded" and tokens[2].convert == ""


@pytest.mark.parametrize("spec", ["actor actor", "actor%", "amount$~soon", "9lives"])
def test_parse_producer_spec_refuses_bad_tokens(spec: str) -> None:
    with pytest.raises(ValueError, match="producer"):
        parse_producer_spec(spec)


def test_producer_as_of_token_defaults_to_today() -> None:
    from datetime import date

    def report(store: Store, *, as_of: str) -> str:
        return as_of

    produce = producer(report, "as_of@")
    with Store.open(":memory:") as store:
        assert produce(store, argparse.Namespace(as_of=None)) == date.today().isoformat()
        assert produce(store, argparse.Namespace(as_of="2027-01-01")) == "2027-01-01"


def test_producer_date_token_passes_date_object() -> None:
    from datetime import date

    def report(store: Store, *, as_of: date) -> date:
        return as_of

    produce = producer(report, "as_of!")
    with Store.open(":memory:") as store:
        assert produce(store, argparse.Namespace(as_of="2027-01-01")) == date(2027, 1, 1)
        assert produce(store, argparse.Namespace(as_of=None)) == date.today()


def test_producer_refuses_kwarg_the_function_does_not_take() -> None:
    with pytest.raises(ValueError, match="takes no 'owner'"):
        producer(_record, "actor owner")


def test_no_assigned_lambda_noqa_remains_in_cli_modules() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "truemark"
    offenders = [
        path.name
        for path in sorted(root.glob("cli_*.py"))
        if "noqa: E731" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []
