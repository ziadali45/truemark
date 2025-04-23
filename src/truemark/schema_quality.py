"""Quality-system migrations (versions 32-39).

Branches, proficiency testing, audits, documents, certifications,
notifications, snapshots and procedure revisions. Split from
schema_extensions at the version seam; ordering and SQL are
unchanged, schema.py concatenates the tuples in version order.
"""

QUALITY_MIGRATIONS: tuple[tuple[int, str, str], ...] = (
    (
        34,
        "internal audits, findings and CAPA actions",
        """
        CREATE TABLE internal_audits (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            scope TEXT NOT NULL,
            lead_auditor TEXT NOT NULL,
            branch_id INTEGER REFERENCES branches(id),
            planned_on TEXT NOT NULL,
            started_on TEXT,
            completed_on TEXT,
            status TEXT NOT NULL DEFAULT 'planned'
                CHECK (status IN ('planned', 'in_progress', 'completed', 'cancelled')),
            conclusion TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE audit_findings (
            id INTEGER PRIMARY KEY,
            audit_id INTEGER NOT NULL REFERENCES internal_audits(id),
            code TEXT NOT NULL UNIQUE,
            clause TEXT NOT NULL DEFAULT '',
            severity TEXT NOT NULL
                CHECK (severity IN ('observation', 'minor', 'major')),
            description TEXT NOT NULL,
            evidence TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'closed')),
            raised_on TEXT NOT NULL,
            closed_on TEXT,
            closure_note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX audit_findings_audit_idx ON audit_findings (audit_id, status);
        CREATE TABLE capa_actions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            finding_id INTEGER REFERENCES audit_findings(id),
            nonconformance_id INTEGER REFERENCES nonconformances(id),
            kind TEXT NOT NULL CHECK (kind IN ('corrective', 'preventive')),
            description TEXT NOT NULL,
            owner TEXT NOT NULL,
            due_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'done', 'verified', 'cancelled')),
            completed_on TEXT,
            completion_note TEXT NOT NULL DEFAULT '',
            verified_by TEXT NOT NULL DEFAULT '',
            verified_on TEXT,
            verification_note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX capa_actions_status_idx ON capa_actions (status, due_on);
        CREATE INDEX capa_actions_finding_idx ON capa_actions (finding_id, status);
        """,
    ),
    (
        35,
        "controlled documents and revisions",
        """
        CREATE TABLE controlled_documents (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            kind TEXT NOT NULL
                CHECK (kind IN ('procedure', 'work_instruction', 'form', 'policy', 'manual')),
            owner TEXT NOT NULL,
            review_interval_months INTEGER NOT NULL DEFAULT 12
                CHECK (review_interval_months BETWEEN 1 AND 60),
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'obsolete')),
            created_on TEXT NOT NULL
        );
        CREATE TABLE document_revisions (
            id INTEGER PRIMARY KEY,
            document_id INTEGER NOT NULL REFERENCES controlled_documents(id),
            revision INTEGER NOT NULL CHECK (revision >= 1),
            summary TEXT NOT NULL,
            author TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft', 'approved', 'superseded', 'withdrawn')),
            created_on TEXT NOT NULL,
            approved_by TEXT NOT NULL DEFAULT '',
            approved_on TEXT,
            effective_on TEXT,
            next_review_on TEXT,
            UNIQUE (document_id, revision)
        );
        CREATE INDEX document_revisions_doc_idx
            ON document_revisions (document_id, status);
        """,
    ),
    (
        36,
        "technician certifications, training and procedure authorizations",
        """
        CREATE TABLE technician_certifications (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            title TEXT NOT NULL,
            issuer TEXT NOT NULL DEFAULT '',
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'revoked')),
            revoked_on TEXT,
            revoke_reason TEXT NOT NULL DEFAULT '',
            CHECK (expires_on > issued_on)
        );
        CREATE INDEX certifications_tech_idx
            ON technician_certifications (technician_id, status, expires_on);
        CREATE TABLE training_records (
            id INTEGER PRIMARY KEY,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            course TEXT NOT NULL,
            provider TEXT NOT NULL DEFAULT '',
            completed_on TEXT NOT NULL,
            hours REAL NOT NULL DEFAULT 0 CHECK (hours >= 0),
            outcome TEXT NOT NULL DEFAULT 'attended'
                CHECK (outcome IN ('pass', 'fail', 'attended')),
            certificate_ref TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX training_tech_idx ON training_records (technician_id, completed_on);
        CREATE TABLE procedure_authorizations (
            id INTEGER PRIMARY KEY,
            technician_id INTEGER NOT NULL REFERENCES technicians(id),
            procedure_id INTEGER NOT NULL REFERENCES procedures(id),
            authorized_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            authorized_by TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'suspended', 'revoked')),
            status_reason TEXT NOT NULL DEFAULT '',
            CHECK (expires_on > authorized_on)
        );
        CREATE INDEX authorizations_tech_idx
            ON procedure_authorizations (technician_id, procedure_id, status);
        """,
    ),
    (
        37,
        "customer notification batches and queued notices",
        """
        CREATE TABLE notification_batches (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL
                CHECK (kind IN ('due_reminder', 'certificate_ready', 'overdue_digest')),
            created_on TEXT NOT NULL,
            created_by TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'generated'
                CHECK (status IN ('generated', 'exported')),
            exported_on TEXT
        );
        CREATE TABLE notifications (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES notification_batches(id),
            dedupe_key TEXT NOT NULL UNIQUE,
            recipient TEXT NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued', 'exported', 'acknowledged')),
            acknowledged_on TEXT
        );
        CREATE INDEX notifications_batch_idx ON notifications (batch_id, status);
        """,
    ),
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
