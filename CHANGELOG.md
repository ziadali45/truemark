# Changelog

All notable changes to Truemark are documented here. The format follows
Keep a Changelog and versions follow Semantic Versioning.

## [Unreleased]

## [0.3.0] - 2024-12-25

### Added

- Uncertainty budgets per procedure (GUM components, combined and
  expanded uncertainty, Welch-Satterthwaite degrees of freedom),
  decision-rule variants (guard band / simple acceptance) recorded
  per job, and budget snapshots frozen onto certificates.
- Traceability chains between reference standards with validation
  at certificate issue, standard findings, recall impact analysis
  and nonconformance auto-raise.
- Instrument custody: check-in/check-out/transfers with condition,
  shipping labels, ready-to-ship and overdue-return tracking.
- Quotations with price snapshots converting to jobs on acceptance;
  invoice payments, credit notes, customer credit terms and due
  dates, sales tax rate with per-invoice snapshot, payment
  reminders with escalation levels.
- Environmental condition readings with per-procedure limits and
  warn/block completion policy.
- Actor registry with roles, segregation of duties, and audit
  queries by actor/entity/period with pagination.
- Service contracts with periodic job generation, certificate
  amendment/reissue chains, external standard recalibration
  orders, technician competency records and reports, capacity
  planning with assignment suggestions.
- Drift/SPC watchlist, decision-margin and risk reports, actor
  activity and quote-conversion analytics, backup inventory /
  compare / restore drill, job import and wider exports.
- Structured JSON logging, `health` command, Dockerfile and
  compose file, tag-triggered release workflow.

### Changed

- Receivables reports are net of payments and credit notes;
  reports module split at real seams with a re-export facade.

## [0.2.0] - 2024-12-25

### Added

- CSV/JSON import for customers, instruments and reference standards
  with per-row savepoints and loud partial-failure reporting; export
  for jobs, certificates, invoices and due lists.
- Verified SQLite backup and atomic restore with integrity,
  foreign-key and schema-version checks.
- Calibration procedure templates per instrument type, applying a
  template to a job, and technician competency gates at assignment,
  application and completion.
- Scheduling depth: promised-date risk, technician workload,
  expiring-standard impact and overdue escalations.
- Pagination on every entity list; lab summary turnaround and pass
  rate; revenue by customer and period.
- Operations reports: technician performance, customer activity,
  invoice and nonconformance aging, reference standard usage, due and
  promised forecasts, instrument history, job audit timeline, and
  certificate and invoice registers.
- Command reference, reporting and scheduling guides and an
  operations runbook, pinned by tests; pinned dev lockfile;
  SECURITY.md and a CI dependency audit.

### Fixed

- Typed errors instead of a bare assert in the lab summary; sqlite
  integrity errors wrapped as conflicts; migration splitting that
  preserves semicolons in literals; backup placement on filesystems
  without hard links; certificate issuance fetches the job once.

## [0.1.0] - 2024-12-25

### Added

- Initial calibration laboratory foundation: customers, technicians,
  reference standards, instruments, calibration jobs, measurement decisions,
  certificates, nonconformances, scheduling and billing.
