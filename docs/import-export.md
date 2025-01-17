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
