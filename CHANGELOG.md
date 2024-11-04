# Changelog

All notable changes to Truemark are documented here. The format follows
Keep a Changelog and versions follow Semantic Versioning.

## [Unreleased]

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
