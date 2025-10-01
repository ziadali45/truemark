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
    (
        65,
        "procedure execution checklists",
        """
        CREATE TABLE checklist_templates (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            name TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX checklist_templates_procedure_idx
            ON checklist_templates (procedure_id, active);
        CREATE TABLE checklist_steps (
            id INTEGER PRIMARY KEY,
            template_id INTEGER NOT NULL REFERENCES checklist_templates(id),
            position INTEGER NOT NULL CHECK (position >= 1),
            title TEXT NOT NULL,
            instruction TEXT NOT NULL DEFAULT '',
            required INTEGER NOT NULL DEFAULT 1 CHECK (required IN (0, 1)),
            UNIQUE (template_id, position),
            UNIQUE (template_id, title)
        );
        CREATE TABLE job_checklists (
            id INTEGER PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            template_id INTEGER NOT NULL REFERENCES checklist_templates(id),
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'completed')),
            started_by TEXT NOT NULL,
            started_on TEXT NOT NULL,
            completed_on TEXT,
            UNIQUE (job_id, template_id),
            CHECK (completed_on IS NULL OR completed_on >= started_on)
        );
        CREATE INDEX job_checklists_job_idx ON job_checklists (job_id, status);
        CREATE TABLE job_checklist_signoffs (
            id INTEGER PRIMARY KEY,
            job_checklist_id INTEGER NOT NULL REFERENCES job_checklists(id),
            step_id INTEGER NOT NULL REFERENCES checklist_steps(id),
            result TEXT NOT NULL CHECK (result IN ('pass', 'fail', 'na')),
            signed_by TEXT NOT NULL,
            signed_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (job_checklist_id, step_id)
        );
        CREATE INDEX job_checklist_signoffs_idx
            ON job_checklist_signoffs (job_checklist_id, step_id);
        """,
    ),
    (
        66,
        "measurement data-entry validation rules",
        """
        ALTER TABLE measurement_points ADD COLUMN parameter TEXT NOT NULL DEFAULT '';
        ALTER TABLE procedure_points ADD COLUMN parameter TEXT NOT NULL DEFAULT '';
        CREATE TABLE entry_rules (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            parameter TEXT NOT NULL,
            range_low TEXT NOT NULL,
            range_high TEXT NOT NULL,
            unit TEXT NOT NULL,
            resolution TEXT,
            sig_digits INTEGER CHECK (sig_digits BETWEEN 1 AND 15),
            active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            CHECK (CAST(range_high AS REAL) > CAST(range_low AS REAL)),
            CHECK (resolution IS NULL OR CAST(resolution AS REAL) > 0)
        );
        CREATE UNIQUE INDEX entry_rules_live_idx
            ON entry_rules (parameter, unit) WHERE active = 1;
        CREATE INDEX entry_rules_parameter_idx ON entry_rules (parameter, active);
        """,
    ),
    (
        67,
        "certificate reissue chains",
        """
        ALTER TABLE certificates ADD COLUMN reissue_kind TEXT NOT NULL DEFAULT ''
            CHECK (reissue_kind IN
                ('', 'amendment', 'reissue', 'correction', 'lost', 'damaged'));
        ALTER TABLE certificates ADD COLUMN superseded_on TEXT;
        UPDATE certificates SET reissue_kind = 'amendment'
            WHERE supersedes_id IS NOT NULL;
        CREATE INDEX certificates_supersedes_idx
            ON certificates (supersedes_id);
        CREATE INDEX certificates_status_issued_idx
            ON certificates (status, issued_on);
        """,
    ),
    (
        68,
        "customer portal export packs v2",
        """
        CREATE TABLE portal_exports (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            format_version INTEGER NOT NULL CHECK (format_version >= 1),
            scope TEXT NOT NULL CHECK (scope IN ('full', 'incremental')),
            generated_on TEXT NOT NULL,
            since_on TEXT,
            generated_by TEXT NOT NULL,
            manifest_json TEXT NOT NULL,
            pack_checksum TEXT NOT NULL,
            item_count INTEGER NOT NULL CHECK (item_count >= 0),
            CHECK (scope = 'full' OR since_on IS NOT NULL)
        );
        CREATE INDEX portal_exports_customer_idx
            ON portal_exports (customer_id, generated_on, id);
        """,
    ),
)
