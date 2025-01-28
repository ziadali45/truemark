"""Operations migrations (versions 14-23): budgets, custody, billing.

Split from schema.py at the version seam; ordering and SQL are
unchanged, schema.py concatenates the tuples in version order.
"""

OPERATIONS_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        14,
        "uncertainty budget components",
        """
        CREATE TABLE uncertainty_components (
            id INTEGER PRIMARY KEY,
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('type_a', 'type_b')),
            distribution TEXT NOT NULL CHECK (distribution IN
                ('normal', 'rectangular', 'triangular', 'u_shaped')),
            estimate TEXT NOT NULL,
            sensitivity TEXT NOT NULL DEFAULT '1',
            degrees_of_freedom INTEGER
                CHECK (degrees_of_freedom IS NULL OR degrees_of_freedom >= 1),
            source TEXT NOT NULL DEFAULT '',
            UNIQUE (procedure_id, name)
        );
        CREATE INDEX uncertainty_components_procedure_idx
            ON uncertainty_components (procedure_id);
        """,
    ),
    (
        15,
        "job decision rule",
        """
        ALTER TABLE calibration_jobs ADD COLUMN decision_rule TEXT NOT NULL
            DEFAULT 'guard_band'
            CHECK (decision_rule IN ('guard_band', 'simple'));
        """,
    ),
    (
        16,
        "certificate uncertainty snapshot",
        """
        ALTER TABLE certificates ADD COLUMN decision_rule TEXT NOT NULL
            DEFAULT 'guard_band'
            CHECK (decision_rule IN ('guard_band', 'simple'));
        ALTER TABLE certificates ADD COLUMN combined_uncertainty TEXT;
        ALTER TABLE certificates ADD COLUMN expanded_uncertainty TEXT;
        ALTER TABLE certificates ADD COLUMN coverage_factor TEXT;
        ALTER TABLE certificates ADD COLUMN uncertainty_unit TEXT NOT NULL DEFAULT '';
        CREATE TABLE certificate_budget_components (
            id INTEGER PRIMARY KEY,
            certificate_id INTEGER NOT NULL REFERENCES certificates(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            distribution TEXT NOT NULL,
            estimate TEXT NOT NULL,
            sensitivity TEXT NOT NULL,
            standard_uncertainty TEXT NOT NULL,
            contribution TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            UNIQUE (certificate_id, name)
        );
        CREATE INDEX certificate_budget_certificate_idx
            ON certificate_budget_components (certificate_id);
        """,
    ),
    (
        17,
        "standard traceability parent",
        """
        ALTER TABLE reference_standards ADD COLUMN parent_standard_id INTEGER
            REFERENCES reference_standards(id);
        CREATE INDEX standards_parent_idx
            ON reference_standards (parent_standard_id);
        """,
    ),
    (
        18,
        "standard out-of-tolerance findings",
        """
        CREATE TABLE standard_findings (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            standard_id INTEGER NOT NULL REFERENCES reference_standards(id),
            found_on TEXT NOT NULL,
            deviation TEXT NOT NULL,
            description TEXT NOT NULL,
            reported_by TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
            closed_by TEXT NOT NULL DEFAULT '',
            closed_on TEXT,
            resolution TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX standard_findings_standard_idx
            ON standard_findings (standard_id, status);
        """,
    ),
)
