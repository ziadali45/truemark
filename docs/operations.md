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
  risk against their promised dates.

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

## Retention, activity and portal

- `retention report` shows records eligible for archival under
  the retention window; it never deletes.
- `activity actors`, `activity actions`, `activity entity` and
  `activity days` summarise the audit trail.
- `portal pack` exports one customer's summary;
  `instrument timeline`, `instrument gaps`,
  `instrument interval-advice` and `instrument interval-fleet`
  cover service history and drift-based interval advice.
