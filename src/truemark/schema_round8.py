"""Round 8 migrations (versions 79-80).

Certificate signatures are stored apart from the certificate row so
signing never edits an issued certificate; the payload hash and the
previous link in the amendment chain are frozen at signing time.
PT participants carry the circulation and submission-window state
that the scored results alone cannot express. Instrument
criticality is one assessed row per instrument, replaced on
reassessment rather than accumulated. Complaint classifications
keep the root-cause taxonomy apart from the free-text root cause,
and method validations store plan, criteria and results apart so
the verdict is computed from evidence, never typed in.
"""

ROUND8_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        79,
        "certificate signatures, PT participants, instrument criticality",
        """
        CREATE TABLE certificate_signatures (
            id INTEGER PRIMARY KEY,
            certificate_id INTEGER NOT NULL UNIQUE REFERENCES certificates(id),
            algorithm TEXT NOT NULL CHECK (algorithm = 'hmac-sha256'),
            key_id TEXT NOT NULL,
            payload_hash TEXT NOT NULL,
            previous_hash TEXT NOT NULL,
            signature TEXT NOT NULL,
            signed_on TEXT NOT NULL,
            signed_by TEXT NOT NULL
        );
        CREATE TABLE pt_participants (
            id INTEGER PRIMARY KEY,
            round_id INTEGER NOT NULL REFERENCES pt_rounds(id),
            participant_code TEXT NOT NULL,
            participant_name TEXT NOT NULL DEFAULT '',
            is_own_lab INTEGER NOT NULL DEFAULT 0 CHECK (is_own_lab IN (0, 1)),
            circulation_position INTEGER NOT NULL CHECK (circulation_position >= 1),
            status TEXT NOT NULL DEFAULT 'enrolled'
                CHECK (status IN ('enrolled', 'dispatched', 'received',
                                  'returned', 'withdrawn')),
            sample_dispatched_on TEXT,
            sample_received_on TEXT,
            sample_returned_on TEXT,
            submission_deadline TEXT,
            late_accepted_on TEXT,
            late_accepted_by TEXT NOT NULL DEFAULT '',
            late_reason TEXT NOT NULL DEFAULT '',
            UNIQUE (round_id, participant_code),
            UNIQUE (round_id, circulation_position)
        );
        CREATE INDEX pt_participants_round_idx
            ON pt_participants (round_id, circulation_position);
        CREATE TABLE instrument_criticality (
            instrument_id INTEGER PRIMARY KEY REFERENCES instruments(id),
            criticality_class TEXT NOT NULL
                CHECK (criticality_class IN ('critical', 'high', 'standard', 'low')),
            rationale TEXT NOT NULL,
            assessed_on TEXT NOT NULL,
            assessed_by TEXT NOT NULL,
            review_due_on TEXT NOT NULL
        );
        CREATE INDEX instrument_criticality_review_idx
            ON instrument_criticality (review_due_on, criticality_class);
        """,
    ),
    (
        80,
        "complaint classifications and method validations",
        """
        CREATE TABLE complaint_classifications (
            complaint_id INTEGER PRIMARY KEY REFERENCES complaints(id),
            root_cause_category TEXT NOT NULL,
            subcategory TEXT NOT NULL,
            rationale TEXT NOT NULL DEFAULT '',
            classified_on TEXT NOT NULL,
            classified_by TEXT NOT NULL
        );
        CREATE INDEX complaint_classifications_category_idx
            ON complaint_classifications (root_cause_category, subcategory);
        CREATE TABLE method_validations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            method_ref TEXT NOT NULL,
            procedure_id INTEGER REFERENCES procedures(id),
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'running', 'completed',
                                  'approved', 'rejected')),
            owner TEXT NOT NULL DEFAULT '',
            planned_on TEXT NOT NULL,
            due_on TEXT,
            conclusion TEXT NOT NULL DEFAULT '',
            decided_on TEXT,
            decided_by TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE validation_criteria (
            id INTEGER PRIMARY KEY,
            validation_id INTEGER NOT NULL REFERENCES method_validations(id),
            parameter TEXT NOT NULL,
            criterion_kind TEXT NOT NULL
                CHECK (criterion_kind IN ('max_bias', 'max_rsd',
                                          'min_recovery', 'max_uncertainty')),
            limit_value TEXT NOT NULL,
            unit TEXT NOT NULL DEFAULT '',
            UNIQUE (validation_id, parameter, criterion_kind)
        );
        CREATE TABLE validation_results (
            id INTEGER PRIMARY KEY,
            criterion_id INTEGER NOT NULL REFERENCES validation_criteria(id),
            observed_value TEXT NOT NULL,
            measured_on TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX validation_results_criterion_idx
            ON validation_results (criterion_id, measured_on);
        """,
    ),
)
