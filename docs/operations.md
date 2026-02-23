# Operations: notifications, snapshots, currency, subcontracting

## Notifications

- `notification generate-due`, `notification generate-certificates`
  and `notification generate-overdue` queue audited batches with
  stable dedupe keys; nothing is sent directly.
- `notification list`, `notification notices` and
  `notification counts` inspect batches.
- `notification export` renders csv/json/text and marks the batch
  exported; `notification acknowledge` records handling.

## Snapshots and SLA

- `snapshot capture`, `snapshot list`, `snapshot show` and
  `snapshot compare` freeze headline figures for period review.
- `sla summary`, `sla technicians`, `sla branches` measure
  on-time completion; `sla forecast` ranks open jobs by breach
  risk against their promised dates. `sla breach-projection`
  projects each open job's completion from the customer's own
  turnaround history and queue position, `sla customer-risk`
  rolls that risk up per customer, and `sla forecast-record`
  freezes a projection snapshot (`sla forecast-runs`,
  `sla forecast-lines`) so `sla forecast-accuracy` can score it
  once those jobs complete.
- `sla terms` records contract credit terms; `sla assess-credit`
  assesses a period, `sla list` lists credits, `sla settle-credit`
  issues, applies or waives one, and `sla credit-balance`
  totals the outstanding credit.

## Currency

- `currency set-rate` records a dated exchange rate;
  `currency list` shows them, `currency convert` converts exact
  cents, and `currency outstanding` totals issued invoices per
  currency converted to the base. A missing rate is refused.

## Subcontracting

- `subcontract add-lab` and `subcontract labs` manage external
  laboratories; `subcontract send` sends one open job out,
  `subcontract return` records the external certificate,
  `subcontract list` and `subcontract overdue` track orders.
- `subcontract evaluate` scores a supplier from returned orders;
  `subcontract evaluations` lists evaluations, `subcontract standing`
  shows approval standing, and `subcontract evaluations-due`
  lists suppliers due for re-evaluation. Suspended, rejected or
  expired suppliers cannot receive new orders.
- `subcontract audit-plan` plans an audit of a subcontractor; the
  due date follows the latest evaluation risk (approved 24 months,
  conditional or unrated 12, suspended 6, rejected 3, counted from
  the evaluation date). `subcontract audit-schedule` fixes the
  visit and auditor, `subcontract audit-reschedule` moves the
  visit with a recorded reason while the due date stays put,
  `subcontract audit-complete` closes it with outcome and
  findings, and `subcontract audit-cancel` cancels it with a
  reason. `subcontract audits` lists plans by due date and
  `subcontract audit-overdue` is the queue past due. One open
  audit per subcontractor.

## Retention, activity and portal

- `retention report` shows records eligible for archival under
  the retention window; it never deletes.
- `retention policy` sets a record-type policy and
  `retention policies` lists them. `retention hold` places a
  legal hold, `retention holds` lists holds and
  `retention release-hold` releases one.
- `retention archive-assess` freezes eligible and held counts,
  `retention archive-batches` lists batches,
  `retention archive-approve` and `retention archive-reject`
  decide them with separation of duties,
  `retention archive-complete` records completion, and
  `retention archive-summary` totals the programme.
  `retention archive-search` searches batches by text, status or
  record type; `retention drill-schedule`, `retention drills`,
  `retention drill-complete`, `retention drill-cancel`,
  `retention drills-overdue` and `retention drill-summary` run
  restore drills against completed batches.
- `retention disposition-queue` names records past their policy
  cutoff with held ones flagged, `retention disposition-summary`
  counts due, held and executable per type, and
  `retention disposition-execute` dispositions the oldest
  executable records of one type, skipping and counting held
  ones. `retention disposition-executions` and
  `retention disposition-lines` read the execution ledger back,
  and `retention disposition-history` totals what has left by
  record type and method; a record can be dispositioned only once.
- `activity actors`, `activity actions`, `activity entity` and
  `activity days` summarise the audit trail; `activity export` writes a
  hash-chained audit export, `activity verify` checks one, and
  `activity batches` / `activity batch` list and show export batches
  (see `docs/import-export.md`).
- `portal pack` exports one customer's summary;
  `instrument timeline`, `instrument gaps`,
  `instrument interval-advice` and `instrument interval-fleet`
  cover service history and drift-based interval advice.
- `portal export` writes a versioned v2 pack whose manifest
  carries per-section SHA-256 checksums, the generation date
  and the scope; `--scope incremental` limits the pack to
  changes since the customer's previous recorded export.
  `portal exports` lists recorded exports, `portal verify-pack`
  checks a pack file against its manifest and
  `portal verify-export` checks a recorded manifest.
- `certificate reissue` supersedes a current certificate for
  a lost, damaged or plain reissue reason (amendments remain
  `certificate amend`); the predecessor is kept, marked
  superseded with its date. `certificate lineage` walks the
  whole chain, verification of a superseded certificate
  resolves to the certificate now in force, and
  `certificate circulation` reports superseded certificates
  still being presented for verification.

## Instrument loans

- `loan create` reserves an instrument for one customer or
  branch at a daily or weekly rate with an optional deposit
  and per-day overdue rate; one open loan per instrument.
- `loan checkout`, `loan return` (with condition and any
  damage charge) and `loan cancel` move the agreement;
  a good return refunds the deposit, damage or loss applies
  it against the charges.
- `loan charges` shows rental, overdue and damage totals,
  `loan invoice` bills a returned customer loan on its own
  invoice line, and `loan overdue` / `loan summary` report
  late loans and held deposits. Branch loans are reported,
  not invoiced.
