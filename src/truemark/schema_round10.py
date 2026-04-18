"""Round-10 migrations (versions 98+): budget improvement tracking
from sensitivity ranking, and measurement intercomparisons."""

ROUND10_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        98,
        "budget improvement tracking",
        """
        CREATE TABLE budget_improvements (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            component_name TEXT NOT NULL, owner TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'in_progress', 'completed', 'abandoned')),
            baseline_estimate TEXT NOT NULL, baseline_share_pct TEXT NOT NULL,
            baseline_expanded TEXT NOT NULL, leverage_pct TEXT NOT NULL,
            target_estimate TEXT NOT NULL, opened_on TEXT NOT NULL,
            due_on TEXT NOT NULL, closed_on TEXT,
            outcome_note TEXT NOT NULL DEFAULT '', opened_by TEXT NOT NULL,
            CHECK (due_on >= opened_on)
        );
        CREATE INDEX budget_improvements_procedure_idx
            ON budget_improvements (procedure_id, status);
        CREATE TABLE budget_improvement_updates (
            id INTEGER PRIMARY KEY,
            improvement_id INTEGER NOT NULL REFERENCES budget_improvements(id),
            recorded_on TEXT NOT NULL, recorded_by TEXT NOT NULL,
            component_estimate TEXT NOT NULL, share_pct TEXT NOT NULL,
            expanded TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX budget_improvement_updates_idx
            ON budget_improvement_updates (improvement_id, recorded_on);
        """,
    ),
    (
        99,
        "measurement intercomparisons",
        """
        CREATE TABLE intercomparisons (
            id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL, measurand TEXT NOT NULL, unit TEXT NOT NULL,
            reference_value TEXT NOT NULL, reference_uncertainty TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed', 'cancelled')),
            opened_on TEXT NOT NULL, closes_on TEXT NOT NULL,
            opened_by TEXT NOT NULL, closed_on TEXT,
            note TEXT NOT NULL DEFAULT '', CHECK (closes_on >= opened_on)
        );
        CREATE TABLE intercomparison_results (
            id INTEGER PRIMARY KEY,
            intercomparison_id INTEGER NOT NULL REFERENCES intercomparisons(id),
            participant TEXT NOT NULL, value TEXT NOT NULL,
            uncertainty TEXT NOT NULL, reported_on TEXT NOT NULL,
            reported_by TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
            UNIQUE (intercomparison_id, participant)
        );
        CREATE INDEX intercomparison_results_idx
            ON intercomparison_results (intercomparison_id, participant);
        """,
    ),
)
