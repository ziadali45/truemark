# Reporting and pagination

## Pagination

Every entity list command accepts `--limit` (page size, default 50,
maximum 500) and `--offset` (rows to skip, default 0):

```sh
truemark --db lab.db customer list --limit 50 --offset 0
truemark --db lab.db customer list --limit 50 --offset 50
truemark --db lab.db job list --status received --limit 10 --offset 20
```

Ordering is stable for every list (by code, number, or date then code),
so walking offsets until an empty page enumerates the whole set exactly
once. A limit outside 1-500 or a negative offset is refused with exit
code `2`. The same `limit`/`offset` parameters exist on the domain list
functions; omitting `limit` there returns the full list for internal
callers.

Paginated lists: customers, technicians, reference standards,
instruments, jobs, certificates, invoices, procedures and
nonconformances. Invoice pages fetch lines only for the invoices on the
page, in one batched query.

## Summary

`truemark summary` reports counts and money in one aggregate query, plus:

- turnaround for completed jobs: average, fastest and slowest days from
  received to completed (`null` in JSON when nothing has completed);
- certificate outcomes: pass, fail and indeterminate counts and the
  pass rate as a percentage (`null` when no certificate exists).

## Revenue

```sh
truemark --db lab.db report revenue-customer --from 2026-12-01 --to 2026-12-31
truemark --db lab.db report revenue-period --from 2026-12-01 --to 2027-01-31
```

Revenue is recognised on the invoice issue date for issued and paid
invoices only; drafts and voids are excluded. Each row shows the
invoice count, total revenue, outstanding (issued) and collected (paid)
amounts in cents. `revenue-customer` is largest first;
`revenue-period` groups by calendar month (`YYYY-MM`). An end date
before the start date is refused with exit code `2`.

## Reference standard usage

```sh
truemark --db lab.db report standard-usage
```

Each reference standard shows how many jobs it supported (open and
completed), how many certificates those jobs produced, and when it was
last used. Standards never used appear with zero counts, which is how
an unused or newly registered standard is spotted before its
calibration expires. Most used first.

## Operations reports

```sh
truemark --db lab.db report technicians
truemark --db lab.db report customers --as-of 2026-12-20
truemark --db lab.db report invoice-aging --as-of 2026-12-20
truemark --db lab.db report nonconformance-aging --as-of 2026-12-20
truemark --db lab.db report due-forecast --as-of 2026-12-20 --months 12
truemark --db lab.db report promised-forecast --as-of 2026-12-20 --weeks 8
truemark --db lab.db report instrument-history --instrument 1
truemark --db lab.db report job-timeline --job 1
truemark --db lab.db report certificates --from 2026-12-01 --to 2026-12-31
truemark --db lab.db report invoices --as-of 2026-12-20
```

- `technicians` shows completed jobs, average turnaround and
  certificate outcomes per technician, including technicians with no
  completed work yet.
- `customers` shows instruments, overdue instruments, open and
  completed jobs, certificates and outstanding cents per customer,
  attention first.
- `invoice-aging` buckets outstanding issued invoices into current,
  31-60, 61-90 and over-90-day buckets; empty buckets are shown.
- `nonconformance-aging` lists open nonconformances oldest first with
  watch, stale or overdue levels.
- `due-forecast` groups active instruments coming due by calendar
  month, with an overdue period first; `--months` is 1-36.
- `promised-forecast` groups open promised jobs by ISO week, with an
  overdue period first; `--weeks` is 1-26.
- `instrument-history` is the calibration timeline for one instrument:
  every job with its technician, standard, certificate and price.
- `job-timeline` replays the audit trail for one job and the
  measurement, certificate and nonconformance records it produced.
- `certificates` is the certificate register for an issue-date range,
  optionally filtered with `--result pass|fail|indeterminate`.
- `invoices` is the invoice register with customer, line and job
  counts, totals and age; `--status` filters draft, issued, paid or
  void.
- `report uncertainty` is the budget register: components, combined
  and expanded uncertainty and the dominant component per procedure.
- `report understated-uncertainty` flags open-job points whose stated
  uncertainty is below their procedure budget's expanded uncertainty.
- `report unassessable-uncertainty` lists points whose budget cannot
  be computed at all, with the refusal reason per point.
- `report environment` summarises condition readings per location:
  count, temperature and humidity minima, maxima and exact averages,
  and the last recorded day.
- `report environment-history` lists condition readings in a
  `--from`/`--to` range, optionally for one `--location`, for
  compliance review.
- `report statement --customer ID` is the statement of account:
  invoices, payments and credit notes in range with a running
  balance carried from before the range.
- `report overdue-invoices` is the dunning list: issued invoices
  with a balance at least `--min-age-days` old (default 31),
  escalating reminder, urgent, then final. Outstanding everywhere
  is the balance after payments and credit notes.
- `report drift --instrument ID` summarises as-found deviation drift
  per point label: rate per month, spread, out-of-control readings
  and predicted months to tolerance breach.
- `report drift-watchlist` ranks every instrument point with at
  least `--min-readings` calibrations by soonest predicted breach.
- `report actor-activity --from DATE --to DATE` summarises audit
  actions per actor; `report quote-conversion` shows quotation
  outcomes by issue month.
- `report due-reminders --as-of DATE` lists overdue invoices whose
  next payment-reminder level is due.
- `report tax --from DATE --to DATE` shows sales tax by issue month.
- `report capacity --week-of DATE` shows technician booked minutes
  against weekly capacity for that week.
- `report credit-exposure` shows each customer with a credit limit
  or outstanding balance: limit, exposure, headroom and utilisation.
  Issuing an invoice that would exceed the limit is refused, and the
  due date is stamped from the customer's payment terms.

- `report budget-sensitivity --procedure ID` ranks a procedure
  budget's components by variance share, with the expanded
  uncertainty each component would give if halved, so improvement
  effort goes where it actually moves the result.

Every report accepts `--json`. Invalid ranges, horizons and filter
values are refused with exit code `2`; unknown instrument or job ids
are refused rather than returning an empty timeline.
