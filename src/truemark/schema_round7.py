"""Round-7 migrations (versions 64+).

Appended after schema_round6; schema.py concatenates the tuples
in version order. New migrations are appended here, never edited
after release.
"""

ROUND7_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        64,
        "structured error event log",
        """
        CREATE TABLE error_events (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL,
            command TEXT NOT NULL,
            message TEXT NOT NULL,
            actor TEXT NOT NULL DEFAULT '',
            exit_code INTEGER NOT NULL CHECK (exit_code IN (1, 2)),
            occurred_at TEXT NOT NULL
        );
        CREATE INDEX error_events_code_idx ON error_events (code, occurred_at);
        CREATE INDEX error_events_command_idx ON error_events (command, occurred_at);
        CREATE INDEX error_events_time_idx ON error_events (occurred_at, id);
        """,
    ),
)
