import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from helpers import (
    make_completed_job,
    make_customer,
    make_job,
    make_procedure,
    make_standard,
    seed_lab_cli,
)
from truemark.specs import CalibrationJob, Customer, Procedure, ReferenceStandard
from truemark.store import Store


@pytest.fixture()
def store() -> Iterator[Store]:
    """A fresh in-memory laboratory database per test."""
    with Store.open(":memory:") as opened:
        yield opened


@pytest.fixture()
def customer(store: Store) -> Customer:
    """The default ACME customer, seeded through the domain creator."""
    return make_customer(store)


@pytest.fixture()
def job(store: Store) -> CalibrationJob:
    """JOB-1 with its own customer, instrument, technician, standard."""
    return make_job(store)


@pytest.fixture()
def completed_job(store: Store) -> CalibrationJob:
    """JOB-1 completed with one measured point, ready to certify."""
    return make_completed_job(store)


@pytest.fixture()
def standard(store: Store) -> ReferenceStandard:
    """The default gauge-block reference standard, STD-1."""
    return make_standard(store)


@pytest.fixture()
def procedure(store: Store) -> Procedure:
    """The default caliper procedure, PROC-CAL at competency 3."""
    return make_procedure(store)


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    """Path for a file database the test creates through the CLI."""
    return tmp_path / "lab.db"


@pytest.fixture()
def lab_db(db: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A seeded lab database; seed output is cleared before the test runs."""
    seed_lab_cli(db)
    capsys.readouterr()
    return db
