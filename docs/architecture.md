# Architecture

Truemark is layered so each kind of knowledge has one home:

1. **Declarations** (`specs.py`, `errors.py`) — entity shapes, enumerations
   and typed errors with stable codes and exit codes.
2. **Primitives** (`money.py`, `dates.py`, `validation.py`, `decisions.py`)
   — exact USD-cent parsing, calendar arithmetic, input validation and the
   guard-banded pass/fail rule. No I/O.
3. **Persistence** (`store.py`, `schema.py`) — SQLite connection, append-only
   contiguous migrations, `BEGIN IMMEDIATE` transactions (nested calls join
   the outer transaction), bound parameters only, `0600` database file and
   the audit trail writer.
4. **Domain rules** (`customers.py`, `technicians.py`, `standards.py`,
   `instruments.py`, `jobs.py`, `measurements.py`, `nonconformances.py`,
   `certificates.py`, `billing.py`, `scheduling.py`, `reports.py`) — one
   module per entity area; cross-entity rules (expired standards, open
   nonconformances, double billing) are checked inside the write
   transaction.
5. **CLI** (`cli.py`, `cli_*.py`, `render.py`) — parse, call, format.
   Renderers never derive values; decisions and totals come from the domain.

Quantities are stored as canonical Decimal text; money is integer cents.
Due dates are derived from the last calibration plus the interval in
calendar months and stored only for set-based due queries.
