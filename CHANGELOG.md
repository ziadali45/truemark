# Changelog

All notable changes to Truemark are documented here. The format follows
Keep a Changelog and versions follow Semantic Versioning.

## [Unreleased]

## [0.11.0] - 2024-12-26

### Added

- Analytics across the registers: complaints, consumables,
  contracts, documents, competencies, certifications,
  training, internal audits, branches and credit holds each
  gain verdict-bearing analytics leaves. Handbook chapter 11
  covers the pattern.
- Accreditation readiness depth: expiry horizon with buckets,
  coverage gaps over a requested interval, per-parameter
  standing claim, CMC profile points, and a ready/at-risk/
  not-ready scorecard with reasons and totals.
- Onboarding analytics: step funnel with true reach,
  activation cycle times and target honesty, owner load,
  stalled tracks, monthly cohorts and per-step durations.
- Data-quality remediation: prioritised working queue,
  queue summary, bulk acknowledge/resolve over filtered
  slices, recurring findings across runs and ageing buckets.
- Capacity scenario comparison: head-to-head winner on
  coping, week-by-week backlog paths, scenario ranking and
  portfolio summary. Handbook chapter 10 covers all four.
- SQL identifiers composed into query text now pass through
  typed allowlists; producer specs are parsed and checked
  against target signatures at registration; assigned-lambda
  noqa suppressions are gone from the CLI modules.

## [0.10.0] - 2024-12-26

### Added

- Budget improvement tracking from sensitivity ranking: open owned
  work against a dominant component with a snapshotted baseline,
  record progress from the live budget, and complete only when the
  live estimate meets target. Overdue, dominant and summary
  reports. Schema migration 98.
- Guarded public certificate lookup CLI: per-source rolling-window
  rate limiting with attempt and reset history, source statistics
  and audited resets that keep the evidence.
- Measurement intercomparisons: rounds around a reference value,
  one result per participant, En-number assessment, participant
  history, overdue rounds and register summary. Schema
  migration 99.
- Operator handbook chapter 6: budget improvement, guarded lookup
  and intercomparison procedure.
- Validity export, audit readiness, customer onboarding and
  record history depth. Handbook chapter 7. Schema
  migrations 100-101.
- Invoice payment plans with instalment tracking, technician
  training plans with assessed completion, and document revision
  sections with diff summaries. Handbook chapter 8. Schema
  migrations 102-104.
- Data-quality rules engine: a sixteen-check catalogue bound to
  rules with severity and threshold, a starter rule pack,
  evaluation runs with stored findings, acknowledge/resolve/waive
  lifecycle, time-boxed suppressions counted at evaluation, and
  severity/entity/effectiveness/trend reports. Schema
  migrations 105 and 107.
- Capacity what-if analysis: breakeven demand multiplier,
  required extra minutes, required demand cut, single-lever
  table, saved lever-bundle plans with adopt/discard decisions,
  and staffing-ramp simulation with latest-start answers.
  Schema migration 106. Handbook chapter 9 covers data quality
  and capacity what-if.

## [0.9.0] - 2024-12-26

### Added

- Optional Sentry error tracking: with `TRUEMARK_SENTRY_DSN` set,
  unhandled CLI exceptions are captured to that project (frame
  locals, user and host name stripped); without it, no network
  calls are made. A malformed DSN refuses to run.
- Measurement replicates with summary statistics, and statistical
  outlier review of replicate sets: Grubbs and Dixon Q together,
  per point or job-wide, with flag/hold/release/confirm decisions.
  Open reviews block job completion; releasing needs a second
  person. Schema migration 85.
- Traceability lineage graph export as Graphviz DOT or JSON, for
  all standards or one standard's chain plus descendants, with
  node health judged on the as-of day.
- Customer SLA breach forecasting: per-job completion projections
  from customer turnaround history and queue position, risk tiers,
  per-customer rollup, frozen forecast snapshots and accuracy
  scoring against completed jobs. Schema migration 86.
- Technician workload balancing: load tiers in backlog weeks,
  rebalance suggestions with before/after queues, and guarded
  apply (single or suggested list) recorded with reasons.
  Schema migration 87.
- Equipment replacement planning: age/condition/cost scoring,
  replacement schedule, budget rollup by year and category, and
  replacement plans that freeze the justifying score.
  Schema migration 88.
- Operator handbook chapter 3: breach forecasting, workload
  balancing and equipment replacement procedure.
- Audit finding recurrence escalations, retention disposition
  executions with held-record skipping, and invoice disputes
  with credit-note resolution. Schema migrations 89-91.
  Handbook chapter 4 covers recurrence, disposition and
  disputes.
- Inter-branch transfer pricing rules and charges with
  settlement nets, method uncertainty validation studies with
  frozen criteria and separated sign-off, and backup
  verification schedules whose clock runs from the last
  passing drill. Schema migrations 92-94. Handbook chapter 5
  covers transfer pricing, uncertainty studies and backup
  proof.
- Frozen scheduling move suggestion runs with guarded apply
  that re-checks every guard live, competency renewal bookings
  booked from the coverage forecast and completed by recording
  the renewed assessment, and per-source rate limiting for the
  public certificate lookup with every attempt logged and
  resets that keep history. Schema migrations 95-97.

### Changed

- Presented-code checks log outside the actor registry, so a
  public check is neither refused by the registry nor recorded
  under a constant pseudo-actor; missing promise, credit hold
  and programme entry records raise NotFoundError like every
  other lookup; lookup source statistics aggregate in one
  query. Duplication block ceiling ratcheted down to 26.
- Round-7 schema migrations 76–78 split into their own module so
  no source file exceeds 500 lines; SQL unchanged.
- SLA and schedule CLI leaves registered table-driven from spec
  rows; command surface and flags unchanged apart from the new
  leaves above. An `.editorconfig` now mirrors the ruff settings
  so editors agree with CI before the format check runs.

## [0.8.0] - 2024-12-25

### Added

- Promise renegotiation with limits and history, customer credit
  holds (manual placement, level-4 sweep, guarded release; holds
  block new jobs), and audit programme scheduling into real audits
  with link, outcomes and sync. Consumable reorder report from
  issue rates, and an operator handbook pinned to the command
  surface.
- Uncertainty budget sensitivity ranking (variance shares, dominant
  set, halving what-ifs, required shrink factor), job scheduling
  optimisation report (backlog weeks, improving move suggestions,
  unassigned urgency), public certificate lookup by number with a
  forgery signal from the check log, and competency coverage
  cliffs with renewal forecasting. Handbook chapter 2 covers the
  weekly scheduling, cover, lookup and uncertainty routines.

### Changed

- Duplication ceilings ratcheted down to the measured level
  (24.5% filtered, 35 repeated blocks); shared raw point-spec and
  week-figure types factored out.
- Rule, promise and audit-batch lookups filter in SQL through the
  shared row mapper and page clause.

## [0.7.0] - 2024-12-25

### Added

- Uncertainty Monte Carlo cross-checks against analytic budgets,
  certificate amendment chains and reissue, multi-site transfer
  depth, and a recall workflow from standard findings through
  party notification, return and gated closure.
- Proficiency-testing analytics (trend, bias, provider and
  parameter performance), equipment depreciation policies with
  schedules, book-value reporting and disposal write-offs.
- Invoice dunning depth: a four-level escalation policy ending
  in a work hold, per-invoice reminder schedules, promise-to-pay
  tracking with kept/broken verification, and a per-level
  reminder effectiveness report.
- Risk-based audit programme planning: programme entries whose
  risk sets audit frequency, planned dates across the year, and
  a coverage report of planned versus completed audits by area
  and clause.

### Changed

- Reminder levels are derived from the dunning policy table;
  f-string SQL in backup, health and invoice listing was
  replaced with literal queries and bound parameters.
- The whole tree is ruff-format clean; duplicated test fixtures
  were factored into shared helpers.

## [0.6.0] - 2024-12-25

### Added

- Uncertainty budget templates per parameter and range, with
  second-person approval, evaluation, variance shares and
  application into procedure budgets.
- Calibration data review: named second-person reviewer,
  data-computed checklist, findings, and a completion gate that
  recomputes the checklist on the completion day.
- Out-of-tolerance impact workflow: severity from deviation
  ratio, affected certificate/job assessment, customer
  notification, actions and gated closure.
- Equipment intermediate checks with quarantine and second-person
  release; environmental alarm rules with sustained-breach
  events, acknowledgement and auto-resolution.
- Invoicing tax jurisdictions with rate periods, customer tax
  profiles, exemption handling and per-invoice determinations.
- Lab capacity simulation: deterministic weekly demand versus
  rostered availability, backlog, saved runs, comparison and
  sensitivity analysis.
- Audit trail export with SHA-256 hash chain and optional
  HMAC sealing; versioned JSON bundle export/import with
  checksum and per-record conflict reporting.
- Consumables inventory from a movement ledger with low-stock,
  FEFO expiry and valuation; customer asset register snapshots
  with reconciliation against instruments on file.

### Changed

- Structured logging now runs on structlog (the one runtime
  dependency), with the same JSON shape and redaction.
- SLA lateness aggregates in SQL; availability and capacity
  reports batch their queries; SQL identifiers in the record
  layer are allowlist-validated.
- Dependency audit and the release job install from `uv.lock`;
  uncomputable uncertainty budgets report their refusal reason
  instead of blank rows.

## [0.5.0] - 2024-12-25

### Added

- Structured logging with sensitive-field redaction, command
  metrics with Prometheus rendering, and deeper health checks.
- Calibration interval optimisation history: frozen advice,
  apply/reject decisions and stale-review refusal.
- Measurement equipment asset lifecycle with straight-line book
  value, maintenance states and terminal disposal.
- Accreditation scope and CMC management with claim checks and
  assessment-driven suspension.
- Customer contract SLA credits assessed from promised dates,
  with issue/apply/waive settlement.
- Complaints workflow with severity response deadlines,
  corrective-action closure and satisfaction scoring.
- Supplier evaluation for subcontractors with weighted scoring,
  approval standing and a send gate for suspended suppliers.
- Data retention policies, legal holds and archive batches with
  separation-of-duties approval; assessment never deletes.
- Certificate verification codes and QR payloads with a logged
  check outcome for every presentation.
- Batch job operations (transition, assign, promise) with
  per-job savepoints and partial-failure reporting.
- Demand forecasting by procedure from monthly job history,
  with approval, period rollups and accuracy scoring.
- Technician roster: lab holidays, leave requests and decisions,
  derived availability and prorated available minutes.
- Versioned price lists with effective dating, activation that
  retires overlaps, and price resolution by date.
- Planning guide and runbook cadence covering the new groups;
  container image build and smoke test in CI.

### Changed

- Schema split into foundation, operations, extensions, quality
  and latest migration modules; job lifecycle split from jobs.
- CLI wiring compressed through shared leaf options and test
  setup through shared helpers, with duplication ceilings
  ratcheted down and coverage floor raised to 95.5.

### Fixed

- Release workflow version check reads the dynamic version
  source instead of a static project version.
- Older-schema backup test covers migrations through 55.

## [0.4.0] - 2024-12-25

### Added

- Multi-branch labs: branches, per-branch scoping of technicians,
  standards and jobs, inter-branch transfers with custody, branch
  summaries and consolidation reporting.
- Proficiency testing: PT rounds and participant results with exact
  z-scores and En numbers, outlier flags, and corrective-action
  linkage to nonconformances.
- Internal audit and CAPA: audit plans and findings, corrective and
  preventive actions with verification, and controlled documents
  with revisions, approvals and review-due tracking.
- Technician certification lifecycle: certifications with expiry,
  training records, and a per-procedure authorization matrix that
  can block job assignment.
- Customer notifications: idempotent due-date, certificate-ready and
  overdue reminder batches with CSV/JSON/text export (no sending).
- Operations depth: report snapshots, customer portal pack,
  instrument history and interval advice, procedure revisions,
  multi-currency invoicing with exchange rates, subcontracting,
  SLA and activity analytics, retention eligibility, workload
  forecast, risk register, management-review pack and customer
  feedback.
- Statistics library: control charts, drift regression, Monte Carlo
  uncertainty propagation, unit conversion, business days,
  significant figures, tolerance stack-up, gauge R&R, process
  capability, one-way ANOVA, Grubbs outlier test and Weibull
  reliability fitting.
- Real `uv.lock` generated from the dev extra; CI installs with
  `uv sync --locked` and keeps pip-audit on the pinned lockfile.

### Changed

- `cli_reports.py` and `schema.py` split at real seams; shared CLI
  and record helpers factored into `cli_common.py` / `records.py`.
- Invoice creation accepts a currency (default EGP), so
  outstanding-by-currency reporting reflects real invoice currencies.
- Technician load is one query (no per-job N+1); record type hints
  are cached per class.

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
