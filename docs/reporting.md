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
