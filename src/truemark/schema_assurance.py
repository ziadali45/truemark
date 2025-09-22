"""Assurance migrations (versions 44-46): intervals, assets, scope.

Split from schema_latest at the version seam; ordering and SQL are
unchanged, schema.py concatenates the tuples in version order.
"""

ASSURANCE_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        44,
        "calibration interval reviews",
        """
        CREATE TABLE interval_reviews (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            instrument_id INTEGER NOT NULL REFERENCES instruments(id),
            reviewed_on TEXT NOT NULL,
            reviewed_by TEXT NOT NULL,
            current_months INTEGER NOT NULL CHECK (current_months BETWEEN 1 AND 120),
            recommended_months INTEGER NOT NULL
                CHECK (recommended_months BETWEEN 1 AND 120),
            action TEXT NOT NULL CHECK (action IN ('extend', 'shorten', 'keep')),
            worst_ratio TEXT NOT NULL,
            jobs_considered INTEGER NOT NULL CHECK (jobs_considered >= 0),
            rationale TEXT NOT NULL DEFAULT '',
            decision TEXT NOT NULL DEFAULT 'pending'
                CHECK (decision IN ('pending', 'applied', 'rejected')),
            decided_by TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            decision_note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX interval_reviews_instrument_idx
            ON interval_reviews (instrument_id, reviewed_on);
        CREATE INDEX interval_reviews_decision_idx
            ON interval_reviews (decision, reviewed_on);
        """,
    ),
    (
        45,
        "measurement equipment assets",
        """
        CREATE TABLE equipment_assets (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            serial TEXT NOT NULL DEFAULT '',
            supplier TEXT NOT NULL DEFAULT '',
            acquired_on TEXT NOT NULL,
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            useful_life_months INTEGER NOT NULL
                CHECK (useful_life_months BETWEEN 1 AND 600),
            salvage_cents INTEGER NOT NULL DEFAULT 0 CHECK (salvage_cents >= 0),
            branch_id INTEGER REFERENCES branches(id),
            status TEXT NOT NULL DEFAULT 'in_service'
                CHECK (status IN ('in_service', 'maintenance', 'retired', 'disposed')),
            disposed_on TEXT,
            disposal_method TEXT NOT NULL DEFAULT ''
                CHECK (disposal_method IN ('', 'sold', 'scrapped', 'donated', 'returned')),
            disposal_proceeds_cents INTEGER NOT NULL DEFAULT 0
                CHECK (disposal_proceeds_cents >= 0),
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX equipment_assets_status_idx
            ON equipment_assets (status, category);
        CREATE TABLE asset_events (
            id INTEGER PRIMARY KEY,
            asset_id INTEGER NOT NULL REFERENCES equipment_assets(id),
            kind TEXT NOT NULL
                CHECK (kind IN ('acquired', 'maintenance_start', 'maintenance_end',
                                'retired', 'disposed', 'returned_to_service')),
            occurred_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0)
        );
        CREATE INDEX asset_events_asset_idx ON asset_events (asset_id, occurred_on);
        """,
    ),
    (
        46,
        "accreditation scope and CMC tables",
        """
        CREATE TABLE accreditation_scopes (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            parameter TEXT NOT NULL,
            instrument_type TEXT NOT NULL DEFAULT '',
            range_low TEXT NOT NULL,
            range_high TEXT NOT NULL,
            unit TEXT NOT NULL,
            cmc_value TEXT NOT NULL,
            cmc_kind TEXT NOT NULL DEFAULT 'absolute'
                CHECK (cmc_kind IN ('absolute', 'relative_ppm')),
            coverage_factor TEXT NOT NULL DEFAULT '2',
            branch_id INTEGER REFERENCES branches(id),
            valid_from TEXT NOT NULL,
            valid_to TEXT,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'withdrawn')),
            accrediting_body TEXT NOT NULL DEFAULT '',
            certificate_ref TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX accreditation_scopes_parameter_idx
            ON accreditation_scopes (parameter, status);
        CREATE TABLE scope_assessments (
            id INTEGER PRIMARY KEY,
            scope_id INTEGER NOT NULL REFERENCES accreditation_scopes(id),
            assessed_on TEXT NOT NULL,
            assessor TEXT NOT NULL,
            outcome TEXT NOT NULL
                CHECK (outcome IN ('confirmed', 'extended', 'reduced', 'suspended')),
            note TEXT NOT NULL DEFAULT '',
            next_assessment_on TEXT
        );
        CREATE INDEX scope_assessments_scope_idx
            ON scope_assessments (scope_id, assessed_on);
        """,
    ),
)
