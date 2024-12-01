# Command reference

Every leaf command accepts `--json`. Every mutation requires
`--actor`. List commands accept `--limit`/`--offset` pagination
(see `docs/reporting.md`). Exit codes: `0` answered, `1` negative or
partial answer, `2` unusable input or environment.

The list below is pinned by a test against the actual parser surface:
adding or removing a command without updating this page fails the suite.

- `truemark audit`
- `truemark backup create`
- `truemark backup verify`
- `truemark certificate check`
- `truemark certificate issue`
- `truemark certificate list`
- `truemark certificate show`
- `truemark customer activate`
- `truemark customer create`
- `truemark customer deactivate`
- `truemark customer list`
- `truemark customer show`
- `truemark due`
- `truemark export certificates`
- `truemark export due`
- `truemark export invoices`
- `truemark export jobs`
- `truemark import customers`
- `truemark import instruments`
- `truemark import standards`
- `truemark init`
- `truemark instrument check-in`
- `truemark instrument check-out`
- `truemark instrument create`
- `truemark instrument custody`
- `truemark instrument history`
- `truemark instrument label`
- `truemark instrument labels`
- `truemark instrument list`
- `truemark instrument overdue`
- `truemark instrument retire`
- `truemark instrument show`
- `truemark instrument transfer`
- `truemark invoice create`
- `truemark invoice list`
- `truemark invoice show`
- `truemark invoice transition`
- `truemark job apply-procedure`
- `truemark job assign`
- `truemark job create`
- `truemark job decision-rule`
- `truemark job list`
- `truemark job show`
- `truemark job transition`
- `truemark measurement add`
- `truemark measurement list`
- `truemark measurement record`
- `truemark nonconformance close`
- `truemark nonconformance list`
- `truemark nonconformance open`
- `truemark procedure add-component`
- `truemark procedure add-point`
- `truemark procedure budget`
- `truemark procedure components`
- `truemark procedure create`
- `truemark procedure deactivate`
- `truemark procedure list`
- `truemark procedure points`
- `truemark procedure price`
- `truemark procedure remove-component`
- `truemark procedure show`
- `truemark quotation accept`
- `truemark quotation add-line`
- `truemark quotation create`
- `truemark quotation decline`
- `truemark quotation expire`
- `truemark quotation list`
- `truemark quotation send`
- `truemark quotation show`
- `truemark report certificates`
- `truemark report customers`
- `truemark report due-forecast`
- `truemark report instrument-history`
- `truemark report invoice-aging`
- `truemark report invoices`
- `truemark report job-timeline`
- `truemark report nonconformance-aging`
- `truemark report promised-forecast`
- `truemark report revenue-customer`
- `truemark report revenue-period`
- `truemark report standard-usage`
- `truemark report technicians`
- `truemark report uncertainty`
- `truemark report understated-uncertainty`
- `truemark restore`
- `truemark schedule escalation`
- `truemark schedule risk`
- `truemark schedule standard-impact`
- `truemark schedule workload`
- `truemark standard chain`
- `truemark standard close-finding`
- `truemark standard create`
- `truemark standard finding`
- `truemark standard findings`
- `truemark standard impact`
- `truemark standard list`
- `truemark standard raise-recall`
- `truemark standard retire`
- `truemark standard set-parent`
- `truemark standard show`
- `truemark summary`
- `truemark technician create`
- `truemark technician deactivate`
- `truemark technician list`
- `truemark technician show`

## Guides

- `docs/import-export.md` — bulk import and export formats.
- `docs/backup-restore.md` — verified backup and atomic restore.
- `docs/procedures.md` — procedure templates and competency gates.
- `docs/uncertainty.md` — uncertainty budgets and decision rules.
- `docs/traceability.md` — traceability chains and recall impact.
- `docs/custody.md` — check-in, transfers, overdue returns, labels.
- `docs/scheduling.md` — risk, workload, standard impact, escalation.
- `docs/reporting.md` — pagination, summary depth, revenue reports.
- `docs/runbook.md` — daily, weekly and incident operations.
- `docs/architecture.md` — module layout and design rules.
- `docs/security.md` — data handling and trust boundaries.
