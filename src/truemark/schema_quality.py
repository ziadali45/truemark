"""Quality-system migrations (versions 32-39).

Branches, proficiency testing, audits, documents, certifications,
notifications, snapshots and procedure revisions. Split from
schema_extensions at the version seam; ordering and SQL are
unchanged, schema.py concatenates the tuples in version order.
"""

QUALITY_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        38,
        "scheduled report snapshots",
        """
        CREATE TABLE report_snapshots (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL
                CHECK (kind IN ('lab_summary', 'operations', 'quality')),
            as_of TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_by TEXT NOT NULL
        );
        CREATE INDEX report_snapshots_kind_idx ON report_snapshots (kind, as_of);
        """,
    ),
    (
        39,
        "procedure revisions",
        """
        CREATE TABLE procedure_revisions (
            id INTEGER PRIMARY KEY,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            revision_no INTEGER NOT NULL CHECK (revision_no >= 1),
            summary TEXT NOT NULL,
            effective_on TEXT,
            approved_by TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'effective', 'superseded')),
            UNIQUE (procedure_id, revision_no)
        );
        CREATE INDEX procedure_revisions_proc_idx
            ON procedure_revisions (procedure_id, status);
        """,
    ),
)
