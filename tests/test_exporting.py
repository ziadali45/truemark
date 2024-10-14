import json
import os
import stat
from pathlib import Path

import pytest

from truemark.errors import ConflictError, ValidationError
from truemark.exporting import serialize, write_export

ROWS: list[dict[str, str | int | bool | None]] = [
    {"code": "JOB-1", "price_cents": 15000, "promised_on": None},
    {"code": "JOB-2", "price_cents": 0, "promised_on": "2026-12-15"},
]
COLUMNS = ("code", "price_cents", "promised_on")


def test_serialize_csv_and_json() -> None:
    assert serialize(ROWS, COLUMNS, "csv") == (
        "code,price_cents,promised_on\nJOB-1,15000,\nJOB-2,0,2026-12-15\n"
    )
    parsed = json.loads(serialize(ROWS, COLUMNS, "json"))
    assert parsed[0] == {"code": "JOB-1", "price_cents": 15000, "promised_on": None}
    assert list(parsed[1]) == list(COLUMNS)


def test_serialize_refuses_bad_format_and_shape() -> None:
    with pytest.raises(ValidationError, match="format must be"):
        serialize(ROWS, COLUMNS, "xml")
    with pytest.raises(ValidationError, match="do not match columns"):
        serialize([{"code": "X"}], COLUMNS, "csv")


def test_write_export_0600_and_no_silent_overwrite(tmp_path: Path) -> None:
    output = tmp_path / "jobs.csv"
    result = write_export(
        entity="jobs", rows=ROWS, columns=COLUMNS, file_format="csv", output=output
    )
    assert result.rows == 2
    assert result.path == str(output)
    assert stat.S_IMODE(os.stat(output).st_mode) == 0o600
    assert output.read_text(encoding="utf-8") == result.content
    with pytest.raises(ConflictError, match="already exists"):
        write_export(entity="jobs", rows=[], columns=COLUMNS, file_format="csv", output=output)
    forced = write_export(
        entity="jobs", rows=[], columns=COLUMNS, file_format="csv", output=output, force=True
    )
    assert forced.rows == 0
    assert output.read_text(encoding="utf-8") == "code,price_cents,promised_on\n"


def test_write_export_to_stdout_and_bad_directory(tmp_path: Path) -> None:
    result = write_export(
        entity="jobs", rows=ROWS, columns=COLUMNS, file_format="json", output=None
    )
    assert result.path is None
    assert result.data[1]["code"] == "JOB-2"
    assert json.loads(result.content)[1]["code"] == "JOB-2"
    with pytest.raises(ValidationError, match="cannot write"):
        write_export(
            entity="jobs",
            rows=ROWS,
            columns=COLUMNS,
            file_format="csv",
            output=tmp_path / "missing" / "jobs.csv",
        )
