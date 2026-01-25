"""Round-9 migrations (versions 85+).

Replicate readings sit apart from the measurement point row: the
point keeps the single as-found/as-left values the certificate is
decided on, while replicates are the repeated readings behind a
statistical review. Outlier reviews snapshot the statistic and
critical value at review time, so a later replicate cannot
rewrite why a job was held.
"""

ROUND9_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        85,
        "measurement replicates and outlier reviews",
        """
        CREATE TABLE measurement_replicates (
            id INTEGER PRIMARY KEY,
            point_id INTEGER NOT NULL REFERENCES measurement_points(id),
            phase TEXT NOT NULL CHECK (phase IN ('as_found', 'as_left')),
            value TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX measurement_replicates_point_idx
            ON measurement_replicates (point_id, phase, id);
        CREATE TABLE outlier_reviews (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            point_id INTEGER NOT NULL REFERENCES measurement_points(id),
            phase TEXT NOT NULL CHECK (phase IN ('as_found', 'as_left')),
            method TEXT NOT NULL CHECK (method IN ('grubbs', 'dixon')),
            sample_size INTEGER NOT NULL CHECK (sample_size >= 3),
            suspect_value TEXT NOT NULL,
            statistic TEXT NOT NULL,
            critical_value TEXT NOT NULL,
            status TEXT NOT NULL
                CHECK (status IN ('clear', 'flagged', 'held', 'released', 'confirmed')),
            reviewed_by TEXT NOT NULL,
            reviewed_on TEXT NOT NULL,
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            decision_note TEXT NOT NULL DEFAULT '',
            CHECK (decided_on IS NULL OR decided_on >= reviewed_on),
            CHECK ((status IN ('released', 'confirmed')) = (decided_on IS NOT NULL))
        );
        CREATE UNIQUE INDEX outlier_reviews_open_idx
            ON outlier_reviews (point_id, phase, method)
            WHERE status IN ('flagged', 'held');
        CREATE INDEX outlier_reviews_job_idx
            ON outlier_reviews (job_id, status, id);
        CREATE INDEX outlier_reviews_point_idx
            ON outlier_reviews (point_id, phase, id);
        """,
    ),
    (
        86,
        "sla breach forecast snapshots",
        """
        CREATE TABLE sla_forecast_runs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            as_of TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            open_jobs INTEGER NOT NULL CHECK (open_jobs >= 0),
            critical_jobs INTEGER NOT NULL CHECK (critical_jobs >= 0),
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE sla_forecast_lines (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES sla_forecast_runs(id),
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            customer_code TEXT NOT NULL,
            promised_on TEXT,
            projected_on TEXT NOT NULL,
            projected_p90_on TEXT NOT NULL,
            risk TEXT NOT NULL
                CHECK (risk IN ('breached', 'critical', 'watch',
                                'comfortable', 'unpromised')),
            queue_position INTEGER NOT NULL CHECK (queue_position >= 1),
            expected_days INTEGER NOT NULL CHECK (expected_days >= 0),
            UNIQUE (run_id, job_id)
        );
        CREATE INDEX sla_forecast_lines_run_idx
            ON sla_forecast_lines (run_id, risk, projected_on);
        CREATE INDEX sla_forecast_lines_job_idx
            ON sla_forecast_lines (job_id, run_id);
        """,
    ),
)
