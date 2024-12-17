"""Imports for actors and environmental readings."""

from pathlib import Path

from helpers import ACTOR
from truemark import actors, environment
from truemark.import_more import import_actors, import_environment
from truemark.store import Store


def test_import_actors(store: Store, tmp_path: Path) -> None:
    path = tmp_path / "actors.csv"
    path.write_text(
        "code,name,role\nalice,Alice,admin\nbob,Bob,technician\ncarol,Carol,reviewer\n",
        encoding="utf-8",
    )
    report = import_actors(store, actor=ACTOR, path=path)
    assert report.imported == 3
    assert report.failed == 0
    assert actors.get_actor_by_code(store, "bob").role == "technician"


def test_import_environment_partial(store: Store, tmp_path: Path) -> None:
    path = tmp_path / "readings.csv"
    path.write_text(
        "location,temperature_c,humidity_pct,recorded_on\n"
        "lab-a,21.5,45,2026-12-10\n"
        "lab-a,hot,45,2026-12-11\n"
        "lab-b,20,40,2026-12-11\n",
        encoding="utf-8",
    )
    report = import_environment(store, actor=ACTOR, path=path)
    assert report.imported == 2
    assert report.failed == 1
    assert len(environment.list_readings(store)) == 2
