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
)
