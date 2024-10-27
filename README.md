# Truemark

Calibration laboratory operations from the command line: customers,
technicians, reference standards with traceability and expiry, customer
instruments, calibration jobs, measurement points with uncertainty-aware
pass/fail decisions, certificates, nonconformances, due-date scheduling and
billing in USD cents.

Truemark stores its data in a single SQLite database file created with
`0600` permissions. Every mutation is recorded in an audit trail with a
required actor.

## Quick start

```sh
python -m truemark --db lab.db init
python -m truemark --db lab.db customer create --actor alice --code ACME --name "Acme Manufacturing"
python -m truemark --db lab.db customer list
```

## Command overview

Every leaf command accepts `--json`; every mutation requires `--actor`.

| Area | Commands |
| --- | --- |
| Database | `init`, `summary`, `due`, `audit` |
| Scheduling | `schedule risk/workload/standard-impact/escalation` |
| Reporting | `report revenue-customer/revenue-period/standard-usage/technicians/customers/invoice-aging/nonconformance-aging` |
| Customers | `customer create/list/show/activate/deactivate` |
| Technicians | `technician create/list/show/deactivate` |
| Reference standards | `standard create/list/show/retire` |
| Instruments | `instrument create/list/show/retire` |
| Jobs | `job create/list/show/assign/transition/apply-procedure` |
| Procedures | `procedure create/list/show/deactivate/add-point/points` |
| Measurements | `measurement add/list/record` |
| Nonconformances | `nonconformance open/list/close` |
| Certificates | `certificate issue/list/check` |
| Invoices | `invoice create/list/show/transition` |
| Import | `import customers/instruments/standards` |
| Export | `export jobs/certificates/invoices/due` |
| Backup | `backup create/verify`, `restore` |

## Decision rule

Measurement decisions are guard-banded: a reading passes only when its
whole uncertainty interval lies inside the tolerance band, fails only when
the whole interval lies outside, and is otherwise `indeterminate`. A
certificate can be issued for a completed, measured job with no open
nonconformances and a reference standard that was usable on the issue date;
issuing advances the instrument's next due date by its interval.

See `docs/architecture.md`, `docs/security.md`, `docs/import-export.md`,
`docs/backup-restore.md`, `docs/procedures.md` and
`docs/scheduling.md` and `docs/reporting.md`. List commands accept
`--limit`/`--offset` pagination.

## Exit codes

- `0` — the command answered successfully.
- `1` — a negative or partial answer (for example a blocked certificate).
- `2` — unusable input or environment (bad arguments, invalid values,
  missing database).

## Licence

MIT. See `LICENSE`.
