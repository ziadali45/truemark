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
    (
        19,
        "instrument custody events and customer address",
        """
        ALTER TABLE customers ADD COLUMN address TEXT NOT NULL DEFAULT '';
        CREATE TABLE custody_events (
            id INTEGER PRIMARY KEY,
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            job_id INTEGER REFERENCES calibration_jobs(id),
            event_type TEXT NOT NULL
                CHECK (event_type IN ('check_in', 'check_out', 'transfer')),
            condition TEXT NOT NULL DEFAULT ''
                CHECK (condition IN ('', 'good', 'worn', 'damaged')),
            location TEXT NOT NULL,
            handled_by TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            expected_return_on TEXT,
            occurred_on TEXT NOT NULL
        );
        CREATE INDEX custody_events_instrument_idx
            ON custody_events (instrument_id, occurred_on, id);
        """,
    ),
    (
        20,
        "quotations with priced lines and procedure list price",
        """
        ALTER TABLE procedures ADD COLUMN price_cents INTEGER NOT NULL DEFAULT 0;
        CREATE TABLE quotations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'sent', 'accepted', 'declined', 'expired')),
            issued_on TEXT NOT NULL,
            valid_until TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE quote_lines (
            id INTEGER PRIMARY KEY,
            quotation_id INTEGER NOT NULL REFERENCES quotations(id),
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            procedure_id INTEGER REFERENCES procedures(id),
            description TEXT NOT NULL,
            unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
            job_id INTEGER REFERENCES calibration_jobs(id)
        );
        CREATE INDEX quote_lines_quotation_idx ON quote_lines (quotation_id, id);
        """,
    ),
    (
        21,
        "invoice payments and credit notes",
        """
        CREATE TABLE payments (
            id INTEGER PRIMARY KEY,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            method TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT '',
            received_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL
        );
        CREATE INDEX payments_invoice_idx ON payments (invoice_id, received_on, id);
        CREATE TABLE credit_notes (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            invoice_id INTEGER NOT NULL REFERENCES invoices(id),
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            reason TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            issued_by TEXT NOT NULL
        );
        CREATE INDEX credit_notes_invoice_idx ON credit_notes (invoice_id, issued_on, id);
        """,
    ),
    (
        22,
        "environmental condition readings and procedure limits",
        """
        CREATE TABLE environment_readings (
            id INTEGER PRIMARY KEY,
            location TEXT NOT NULL,
            temperature_c TEXT NOT NULL,
            humidity_pct TEXT NOT NULL,
            recorded_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX environment_readings_idx
            ON environment_readings (location, recorded_on, id);
        ALTER TABLE procedures ADD COLUMN temp_min_c TEXT;
        ALTER TABLE procedures ADD COLUMN temp_max_c TEXT;
        ALTER TABLE procedures ADD COLUMN humidity_min_pct TEXT;
        ALTER TABLE procedures ADD COLUMN humidity_max_pct TEXT;
        ALTER TABLE procedures ADD COLUMN env_policy TEXT NOT NULL DEFAULT 'warn'
            CHECK (env_policy IN ('off', 'warn', 'block'));
        """,
    ),
    (
        23,
        "actor registry and lab settings",
        """
        CREATE TABLE actors (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'technician', 'reviewer', 'auditor')),
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE lab_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """,
    ),
)
