# Operations runbook

## Daily opening

Check what is due, at risk, and blocked before assigning work:

```sh
truemark --db lab.db due --within-days 30
truemark --db lab.db schedule risk --within-days 7
truemark --db lab.db schedule escalation
truemark --db lab.db schedule workload --active-only
truemark --db lab.db schedule standard-impact --within-days 30
```

Escalated or critical jobs need a named owner the same day. A standard
expiring with open jobs against it must be recalibrated or the jobs
reassigned to another standard before it expires; completion against an
expired standard is refused.

## End-to-end job walkthrough

The commands below are executed by the test suite against a temporary
database, so they are known to work in order:

```sh
truemark --db lab.db init
truemark --db lab.db customer create --actor alice --code ACME --name Acme
truemark --db lab.db technician create --actor alice --code T01 --name Sam --level 3
truemark --db lab.db standard create --actor alice --code STD-1 --name Blocks --serial GB-1 --traceability NMI-1 --calibrated-on 2026-07-01 --expires-on 2027-06-30 --uncertainty 0.002 --unit mm
truemark --db lab.db instrument create --actor alice --customer 1 --code CAL-1 --description Caliper --serial SN-1 --interval-months 12 --type caliper
truemark --db lab.db procedure create --actor alice --code PROC-CAL --name Caliper --type caliper --required-level 3
truemark --db lab.db procedure add-point --actor alice --procedure 1 --label P1 --nominal 10 --unit mm --tolerance-plus 0.5 --tolerance-minus 0.5 --uncertainty 0.1
truemark --db lab.db job create --actor alice --code JOB-1 --instrument 1 --received-on 2026-12-01 --technician 1 --standard 1 --promised-on 2026-12-15 --price 150.00
truemark --db lab.db job apply-procedure 1 --actor alice --procedure 1
truemark --db lab.db measurement record 1 --actor alice --phase as_found --value 10.9
truemark --db lab.db measurement record 1 --actor alice --phase as_left --value 10.1
truemark --db lab.db job transition 1 --actor alice --to scheduled
truemark --db lab.db job transition 1 --actor alice --to in_progress
truemark --db lab.db job transition 1 --actor alice --to awaiting_review
truemark --db lab.db job transition 1 --actor alice --to completed --on 2026-12-10
truemark --db lab.db certificate check --job 1 --issued-on 2026-12-11
truemark --db lab.db certificate issue --actor alice --job 1 --number CERT-1 --issued-on 2026-12-11
truemark --db lab.db invoice create --actor alice --customer 1 --number INV-1 --jobs 1
truemark --db lab.db invoice transition 1 --actor alice --to issued --on 2026-12-12
truemark --db lab.db summary --as-of 2026-12-20
truemark --db lab.db report revenue-period --from 2026-12-01 --to 2026-12-31
truemark --db lab.db backup create --actor alice --output lab-backup.db
truemark --db lab.db backup verify --file lab-backup.db
truemark --db lab.db export jobs --output jobs.csv
truemark --db lab.db health
```

## Weekly closing

```sh
truemark --db lab.db summary
truemark --db lab.db report revenue-customer --from 2026-12-01 --to 2026-12-31
truemark --db lab.db audit --limit 100
```

Reconcile outstanding invoices against the summary, review open
nonconformances (`nonconformance list --open-only`), and take a backup
before any bulk import.

## Health, logging and containers

`truemark health` verifies SQLite integrity, foreign keys, schema
version and database file permissions; it exits 1 with the problems
listed when anything is unhealthy, so schedulers and the Docker
healthcheck can rely on the exit code.

Operational logs are structured JSON lines, quiet by default
(WARNING). Raise them per command or by environment:

```sh
truemark --db lab.db --log-level INFO customer list
TRUEMARK_LOG_LEVEL=INFO TRUEMARK_LOG_FILE=/var/log/truemark.log truemark customer list
```

Configuration by environment: `TRUEMARK_DB`, `TRUEMARK_LOG_LEVEL`,
`TRUEMARK_LOG_FILE` (see `.env.example`); flags override environment.

Optional error tracking: set `TRUEMARK_SENTRY_DSN` to a Sentry
project DSN and unhandled CLI exceptions are captured there
(type, message, stack trace, command tag; frame locals, user and
host name stripped), in addition to the local `error` log. Typed
refusals are never sent. `TRUEMARK_SENTRY_ENVIRONMENT` names the
deployment (default `production`). Without a DSN nothing leaves
the machine; a malformed DSN refuses to run (exit 2) instead of
silently disabling tracking.

The Docker image runs as a non-root user with the database on the
`/data` volume; its structlog runtime dependency is baked in:

```sh
docker compose run --rm truemark init
docker compose run --rm truemark health
docker compose run --rm truemark customer list
```

## Incidents

- **Database will not open / integrity failure:** stop writing, verify
  the latest backup with `backup verify`, then `restore --force` from
  it. A refused restore leaves the target untouched.
- **Partial import (exit 1):** the JSON report names each refused row;
  good rows already landed. Fix the refused rows and re-import only
  those; re-importing landed rows conflicts on their codes.
- **Certificate blocked (exit 1):** read the error code —
  `open_nonconformance`, `standard_expired`, `competency` and
  `blocked` each name the specific gate. Resolve that gate; never edit
  the database by hand.
- **Overdue escalation:** reassign or re-promise explicitly through a
  new job note; promised dates are history and are not rewritten.
- **Repeated failures / `unhandled_error`:** every reported failure
  is recorded in the database. Review what operators actually hit
  with `error summary --by code` (or `--by command`, `--by actor`,
  `--by exit_code`, `--by day` for the trend),
  inspect one with `error show <id>`, and treat any
  `unhandled_error` row as a defect to report with its command and
  message; the full traceback is in the structured log
  (the "command crashed" event, `exc_info`). Prune only deliberately, as a
  named actor: `error prune --actor <you> --before <date>`.

## Scheduled operations

- **Weekly:** generate due reminders (`notification generate-due`),
  export the batch for the mail tool, and capture an operations
  snapshot (`snapshot capture --kind operations`) so the trend is
  comparable next week.
- **Monthly:** capture `lab_summary` and `quality` snapshots, review
  expiring credentials (`certification expiring`), overdue CAPA
  (`capa overdue`) and documents due for review (`document review-due`).
- **Quarterly:** compare snapshots (`snapshot compare`), run the
  audit programme coverage report (`internal-audit programme`), and
  check proficiency-testing corrective actions are closed.
- **Exchange rates:** record a rate (`currency set-rate`) whenever the
  bank rate moves; conversions use the latest rate on or before the
  date and refuse when none exists — never backfill silently.
- **Demand and roster:** generate the monthly demand forecast
  (`forecast generate`), approve it (`forecast approve`), and check
  last month's accuracy (`forecast accuracy`) before promising
  capacity. Record holidays (`roster holiday`) and decide leave
  (`roster leave-decide`) before checking who is available
  (`roster available`, `roster minutes`).
- **Pricing:** draft next period's prices (`price-list create`,
  `price-list set-price`), review the movement
  (`price-list changes`), then activate (`price-list activate`);
  activation retires overlapping lists and quotations already
  issued keep their snapshotted prices.
- **Quality cadence:** review complaint ageing
  (`complaint ageing`) weekly, accreditation scope assessments
  (`scope assessments`) before any claim check, interval reviews
  (`interval list`) monthly, and supplier standing
  (`subcontract standing`, `subcontract evaluations-due`)
  before sending work out.
- **Retention:** assess archive batches
  (`retention archive-assess`) quarterly; a second person
  approves (`retention archive-approve`), legal holds
  (`retention holds`) block archival, and nothing is deleted
  by the assessment itself.
- **Metrics:** scrape `metrics prometheus` for command counters
  and watch `health` for freelist growth; structured logs are
  JSON lines with sensitive fields redacted.
