"""Operational metrics: labelled counts plus command timings.

Two surfaces share one shape. ``collect_metrics`` reads labelled
series from the database (jobs by status, invoices by status,
audit entries by action) with grouped SQL — never a query per
row. ``record_command`` keeps in-process counters for commands
this process ran, so a long-lived embedding can report duration
and failure counts without parsing logs. ``render_prometheus``
exports both in the Prometheus text exposition format for
scrapers; label values are escaped, never interpolated raw.
"""

import threading
from datetime import date
from typing import NamedTuple

from truemark.store import Store


class Series(NamedTuple):
    name: str
    labels: tuple[tuple[str, str], ...]
    value: float


class CommandStats(NamedTuple):
    command: str
    runs: int
    failures: int
    total_duration_ms: int

    @property
    def average_duration_ms(self) -> float:
        return self.total_duration_ms / self.runs if self.runs else 0.0


class MetricsSnapshot(NamedTuple):
    as_of: date
    schema_version: int
    series: tuple[Series, ...]
    commands: tuple[CommandStats, ...]


_LOCK = threading.Lock()
_COMMANDS: dict[str, CommandStats] = {}


def record_command(command: str, *, duration_ms: int, ok: bool) -> None:
    """Count one finished command in this process."""
    if duration_ms < 0:
        raise ValueError(f"duration_ms must not be negative, got {duration_ms}")
    with _LOCK:
        current = _COMMANDS.get(command, CommandStats(command, 0, 0, 0))
        _COMMANDS[command] = CommandStats(
            command=command,
            runs=current.runs + 1,
            failures=current.failures + (0 if ok else 1),
            total_duration_ms=current.total_duration_ms + duration_ms,
        )


def command_stats() -> tuple[CommandStats, ...]:
    with _LOCK:
        return tuple(_COMMANDS[name] for name in sorted(_COMMANDS))


def reset_command_stats() -> None:
    """Clear in-process counters; for tests and process reconfiguration."""
    with _LOCK:
        _COMMANDS.clear()


def _grouped(store: Store, name: str, label: str, sql: str) -> list[Series]:
    return [Series(name, ((label, str(row[0])),), float(row[1])) for row in store.query_all(sql)]


def collect_metrics(store: Store, *, as_of: date) -> MetricsSnapshot:
    series: list[Series] = []
    series += _grouped(
        store,
        "truemark_jobs",
        "status",
        "SELECT status, COUNT(*) FROM calibration_jobs GROUP BY status ORDER BY status",
    )
    series += _grouped(
        store,
        "truemark_invoices",
        "status",
        "SELECT status, COUNT(*) FROM invoices GROUP BY status ORDER BY status",
    )
    series += _grouped(
        store,
        "truemark_audit_entries",
        "action",
        "SELECT action, COUNT(*) FROM audit_entries GROUP BY action ORDER BY action",
    )
    overdue = store.query_one(
        "SELECT COUNT(*) FROM instruments WHERE status = 'active'"
        " AND next_due_on IS NOT NULL AND next_due_on < ?",
        (as_of.isoformat(),),
    )
    series.append(Series("truemark_overdue_instruments", (), float(overdue[0]) if overdue else 0.0))
    open_nc = store.query_one("SELECT COUNT(*) FROM nonconformances WHERE status = 'open'")
    series.append(
        Series("truemark_open_nonconformances", (), float(open_nc[0]) if open_nc else 0.0)
    )
    return MetricsSnapshot(
        as_of=as_of,
        schema_version=store.schema_version(),
        series=tuple(series),
        commands=command_stats(),
    )


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render_prometheus(snapshot: MetricsSnapshot) -> str:
    """Prometheus text exposition: one gauge per series, counters per command."""
    lines = [f"truemark_schema_version {snapshot.schema_version}"]
    for item in snapshot.series:
        if item.labels:
            labels = ",".join(f'{key}="{_escape_label(value)}"' for key, value in item.labels)
            lines.append(f"{item.name}{{{labels}}} {item.value:g}")
        else:
            lines.append(f"{item.name} {item.value:g}")
    for stats in snapshot.commands:
        label = _escape_label(stats.command)
        lines.append(f'truemark_command_runs_total{{command="{label}"}} {stats.runs}')
        lines.append(f'truemark_command_failures_total{{command="{label}"}} {stats.failures}')
        lines.append(
            f'truemark_command_duration_ms_total{{command="{label}"}} {stats.total_duration_ms}'
        )
    return "\n".join(lines) + "\n"
