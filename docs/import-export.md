# Import and export

## Import

Master data can be imported from CSV (with a header row) or JSON (a list
of objects). The format is taken from the file extension unless `--format`
is given.

```sh
truemark --db lab.db import customers --actor alice --file customers.csv
truemark --db lab.db import instruments --actor alice --file instruments.json
truemark --db lab.db import standards --actor alice --file standards.csv
truemark --db lab.db import actors --actor alice --file actors.csv
truemark --db lab.db import environment --actor alice --file readings.csv
```

Fields per entity:

| Entity | Required | Optional |
| --- | --- | --- |
| customers | `code`, `name` | `email` |
| instruments | `customer_code`, `code`, `description`, `serial`, `interval_months` | `manufacturer`, `model`, `last_calibrated_on` |
| standards | `code`, `name`, `serial`, `traceability_ref`, `calibrated_on`, `expires_on`, `uncertainty`, `unit` | — |
| actors | `code`, `name`, `role` | — |
| environment | `location`, `temperature_c`, `humidity_pct`, `recorded_on` | `notes` |
| jobs | `code`, `instrument_code`, `received_on` | `technician_code`, `standard_code`, `procedure_code`, `promised_on`, `price`, `notes` |

Rules:

- Unknown fields are refused per row, so a misspelled column cannot
  silently import blanks. Exact decimal quantities (such as a standard's
  `uncertainty`) travel as text; a JSON float is refused.
- Instruments reference their customer by `customer_code`, never by
  internal id.
- Every row goes through the same validation as the interactive commands
  and is audited with the importing actor.
- A refused row does not block its neighbours: each row runs in its own
  savepoint inside one transaction. A partial import prints the full
  per-row report (JSON with `--json`), a summary on stderr, and exits
  `1`. A file that cannot be parsed at all exits `2` and imports nothing.

## Export

```sh
truemark --db lab.db export jobs --format csv --output jobs.csv
truemark --db lab.db export certificates --format json
truemark --db lab.db export invoices --output invoices.csv
truemark --db lab.db export due --within-days 60 --output due.csv
truemark --db lab.db export quotations --output quotations.csv
truemark --db lab.db export payments --output payments.csv
truemark --db lab.db export actors --output actors.csv
truemark --db lab.db export environment --output readings.csv
truemark --db lab.db export custody --output custody.csv
```

- Exports use codes, not internal ids, so a file stays meaningful outside
  the database that produced it. Invoice export is one row per invoice
  line, so amounts sum straight from the file.
- `--output` files are created with `0600` permissions and are never
  overwritten unless `--force` is passed.
- Without `--output`, CSV/JSON text goes to stdout; with `--json` the
  rows are rendered as JSON instead.
- `export jobs` accepts `--status`; `export due` accepts `--as-of` and
  `--within-days` (default 30) and flags overdue instruments.

## Bundle v2 (master data between databases)

```sh
truemark --db lab.db export bundle --output bundle.json
truemark --db other.db import bundle --actor alice --file bundle.json
```

A bundle (`format: truemark.bundle`, `version: 2`) carries customers,
technicians, reference standards, procedures with their points, and
instruments — by code, never internal id — plus a SHA-256 checksum over
the canonical entity payload. Re-exporting unchanged data reproduces
the same checksum (`exported_at` is not covered), and export → import
into a fresh database → export reproduces the entity payload exactly,
including inactive/retired records.

Import semantics:

- Wrong format/version, unknown top-level or entity keys, or a checksum
  mismatch refuse the whole file (exit `2`, nothing imported).
- A record that already exists identically is `skipped`; one that exists
  with different data, has unknown fields, or fails a domain rule is a
  `conflict` — never silently overwritten — while its neighbours land.
  Any conflict makes the command exit `1` with the per-record report.
- Records go through the same domain creators as the CLI, in dependency
  order (customers before instruments), whatever the file's key order.

## Audit-trail export and verification

```sh
truemark --db lab.db activity export --actor alice --code EXP-1 --output audit.json
truemark --db lab.db activity verify --file audit.json --actor alice
truemark --db lab.db activity batches
truemark --db lab.db activity batch --code EXP-1
```

Each entry carries a SHA-256 hash chained to its predecessor; the header
records the batch code, filter, entry count, first/last ids and the
chain head, and the batch is recorded in the database (the export itself
is audited after the snapshot, so it never contains itself). Filters:
`--filter-actor`, `--action`, `--entity-type`, `--since`/`--until`,
`--from-id`/`--to-id`. Files are written atomically (`0600`, temp file
plus rename) and never overwritten without `--force`.

`activity verify` recomputes the chain and reports the first mismatching
entry; edited, dropped (truncated), inserted (extended) or reordered
entries fail with exit `1` and the full problem list. A file that is not
parseable as an audit export exits `2`. With `--actor`, the outcome is
recorded on the batch (`verified`/`failed`) when this database knows it,
and a file that disagrees with the recorded count/chain head fails even
if internally consistent.

Threat model: the hash chain is tamper-*evidence*, not authentication —
anyone holding the file can recompute a consistent chain, which is why
the recorded batch head matters. For authentication, set
`TRUEMARK_AUDIT_SIGNING_KEY` in the environment: exports are then sealed
with HMAC-SHA256 under that key (`--sign` refuses to export without
it), and verification requires the same key. The key is read from the
environment only and is never stored in the database or the file.
`--require-signature` makes verification reject unsigned exports.
