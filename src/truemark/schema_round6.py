"""Round-6 migrations (versions 56+).

Appended after schema_latest; schema.py concatenates the tuples
in version order. New migrations are appended here, never edited
after release.
"""

ROUND6_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        56,
        "uncertainty budget templates",
        """
        CREATE TABLE budget_templates (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            parameter TEXT NOT NULL,
            unit TEXT NOT NULL,
            range_low TEXT NOT NULL,
            range_high TEXT NOT NULL,
            coverage_factor TEXT NOT NULL DEFAULT '2',
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'approved', 'retired')),
            created_by TEXT NOT NULL,
            approved_by TEXT NOT NULL DEFAULT '',
            approved_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            CHECK (CAST(range_high AS REAL) > CAST(range_low AS REAL))
        );
        CREATE INDEX budget_templates_parameter_idx
            ON budget_templates (parameter, status);
        CREATE TABLE budget_template_components (
            id INTEGER PRIMARY KEY,
            template_id INTEGER NOT NULL REFERENCES budget_templates(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('type_a', 'type_b')),
            distribution TEXT NOT NULL
                CHECK (distribution IN ('normal', 'rectangular', 'triangular', 'u_shaped')),
            estimate TEXT NOT NULL,
            sensitivity TEXT NOT NULL DEFAULT '1',
            degrees_of_freedom INTEGER CHECK (degrees_of_freedom >= 1),
            source TEXT NOT NULL DEFAULT '',
            UNIQUE (template_id, name)
        );
        CREATE TABLE budget_template_applications (
            id INTEGER PRIMARY KEY,
            template_id INTEGER NOT NULL REFERENCES budget_templates(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            applied_on TEXT NOT NULL,
            applied_by TEXT NOT NULL,
            components_copied INTEGER NOT NULL CHECK (components_copied >= 0),
            replaced_existing INTEGER NOT NULL DEFAULT 0
                CHECK (replaced_existing IN (0, 1))
        );
        CREATE INDEX budget_template_applications_idx
            ON budget_template_applications (procedure_id, applied_on);
        """,
    ),
)
