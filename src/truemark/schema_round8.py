"""Round 8 migrations (version 79): signatures, PT participants, criticality.

Certificate signatures are stored apart from the certificate row so
signing never edits an issued certificate; the payload hash and the
previous link in the amendment chain are frozen at signing time.
PT participants carry the circulation and submission-window state
that the scored results alone cannot express. Instrument
criticality is one assessed row per instrument, replaced on
reassessment rather than accumulated.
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
)
