"""Later migrations (versions 50-55): retention, forecasts, prices.

Versions 40-49 live in the commercial, assurance and partner
modules; ordering and SQL are unchanged, schema.py concatenates.
"""

LATEST_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        50,
        "retention policies and legal holds",
        """
        CREATE TABLE retention_policies (
            id INTEGER PRIMARY KEY,
            record_type TEXT NOT NULL UNIQUE,
            retention_years INTEGER NOT NULL CHECK (retention_years BETWEEN 1 AND 50),
            basis TEXT NOT NULL DEFAULT '',
            updated_on TEXT NOT NULL,
            updated_by TEXT NOT NULL
        );
        CREATE TABLE legal_holds (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            record_type TEXT NOT NULL,
            record_id INTEGER,
            customer_id INTEGER REFERENCES customers(id),
            reason TEXT NOT NULL,
            placed_on TEXT NOT NULL,
            placed_by TEXT NOT NULL,
            released_on TEXT,
            released_by TEXT NOT NULL DEFAULT '',
            release_reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'released'))
        );
        CREATE INDEX legal_holds_record_idx
            ON legal_holds (record_type, record_id, status);
        CREATE INDEX legal_holds_customer_idx ON legal_holds (customer_id, status);
        CREATE TABLE archive_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            record_type TEXT NOT NULL,
            as_of TEXT NOT NULL,
            retention_years INTEGER NOT NULL,
            eligible INTEGER NOT NULL DEFAULT 0,
            held INTEGER NOT NULL DEFAULT 0,
            archived INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'assessed'
                CHECK (status IN ('assessed', 'approved', 'completed', 'rejected')),
            assessed_by TEXT NOT NULL,
            approved_by TEXT NOT NULL DEFAULT '',
            completed_on TEXT,
            note TEXT NOT NULL DEFAULT ''
        );
        """,
    ),
    (
        51,
        "certificate verification codes",
        """
        CREATE TABLE verification_codes (
            id INTEGER PRIMARY KEY,
            certificate_id INTEGER NOT NULL REFERENCES certificates(id),
            code TEXT NOT NULL UNIQUE,
            check_digits TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            issued_by TEXT NOT NULL,
            revoked_on TEXT,
            revoked_by TEXT NOT NULL DEFAULT '',
            revoke_reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'revoked'))
        );
        CREATE INDEX verification_codes_certificate_idx
            ON verification_codes (certificate_id, status);
        CREATE TABLE verification_checks (
            id INTEGER PRIMARY KEY,
            verification_code_id INTEGER REFERENCES verification_codes(id),
            presented_code TEXT NOT NULL,
            checked_on TEXT NOT NULL,
            outcome TEXT NOT NULL
                CHECK (outcome IN ('valid', 'revoked', 'superseded', 'void', 'unknown')),
            channel TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX verification_checks_code_idx
            ON verification_checks (verification_code_id, checked_on);
        """,
    ),
    (
        52,
        "batch job operations",
        """
        CREATE TABLE job_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            operation TEXT NOT NULL
                CHECK (operation IN ('transition', 'assign', 'promise')),
            target_status TEXT NOT NULL DEFAULT '',
            technician_id INTEGER REFERENCES technicians(id),
            promised_on TEXT,
            created_on TEXT NOT NULL,
            created_by TEXT NOT NULL,
            run_on TEXT,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'completed', 'partial', 'failed')),
            succeeded INTEGER NOT NULL DEFAULT 0,
            failed INTEGER NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE job_batch_items (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES job_batches(id),
            job_id INTEGER NOT NULL REFERENCES calibration_jobs(id),
            position INTEGER NOT NULL,
            outcome TEXT NOT NULL DEFAULT 'pending'
                CHECK (outcome IN ('pending', 'succeeded', 'failed', 'skipped')),
            error_code TEXT NOT NULL DEFAULT '',
            error_detail TEXT NOT NULL DEFAULT '',
            UNIQUE (batch_id, job_id)
        );
        CREATE INDEX job_batch_items_batch_idx
            ON job_batch_items (batch_id, position);
        """,
    ),
    (
        53,
        "demand forecasts by procedure",
        """
        CREATE TABLE demand_forecasts (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            generated_on TEXT NOT NULL,
            generated_by TEXT NOT NULL,
            horizon_months INTEGER NOT NULL CHECK (horizon_months BETWEEN 1 AND 24),
            history_months INTEGER NOT NULL CHECK (history_months BETWEEN 1 AND 36),
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'approved', 'superseded')),
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE demand_forecast_lines (
            id INTEGER PRIMARY KEY,
            forecast_id INTEGER NOT NULL REFERENCES demand_forecasts(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            period TEXT NOT NULL,
            expected_jobs TEXT NOT NULL,
            low_jobs TEXT NOT NULL,
            high_jobs TEXT NOT NULL,
            expected_minutes INTEGER NOT NULL DEFAULT 0,
            basis_jobs INTEGER NOT NULL DEFAULT 0,
            UNIQUE (forecast_id, procedure_id, period)
        );
        CREATE INDEX demand_forecast_lines_forecast_idx
            ON demand_forecast_lines (forecast_id, period, procedure_id);
        """,
    ),
    (
        54,
        "technician roster and leave",
        """
        CREATE TABLE lab_holidays (
            id INTEGER PRIMARY KEY,
            holiday_on TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            recorded_by TEXT NOT NULL
        );
        CREATE TABLE technician_leave (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('annual', 'sick', 'training', 'other')),
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'requested'
                CHECK (status IN ('requested', 'approved', 'rejected', 'cancelled')),
            requested_by TEXT NOT NULL,
            decided_by TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            CHECK (ends_on >= starts_on)
        );
        CREATE INDEX technician_leave_technician_idx
            ON technician_leave (technician_id, starts_on, ends_on);
        """,
    ),
    (
        55,
        "versioned price lists",
        """
        CREATE TABLE price_lists (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            effective_to TEXT,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'active', 'retired')),
            created_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            CHECK (effective_to IS NULL OR effective_to >= effective_from)
        );
        CREATE TABLE price_list_items (
            id INTEGER PRIMARY KEY,
            price_list_id INTEGER NOT NULL REFERENCES price_lists(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
            UNIQUE (price_list_id, procedure_id)
        );
        CREATE INDEX price_list_items_list_idx
            ON price_list_items (price_list_id, procedure_id);
        """,
    ),
)
