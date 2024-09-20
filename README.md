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

See `docs/` for architecture, security and the command reference.

## Exit codes

- `0` — the command answered successfully.
- `1` — a negative or partial answer (for example a blocked certificate).
- `2` — unusable input or environment (bad arguments, invalid values,
  missing database).

## Licence

MIT. See `LICENSE`.
