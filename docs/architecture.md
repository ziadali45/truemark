# Architecture

Truemark is layered so each kind of knowledge has one home:

1. **Declarations** (`specs.py`, `errors.py`) — entity shapes, enumerations
   and typed errors with stable codes and exit codes (0 success,
   1 domain refusal, 2 usage error).
2. **Primitives** (`money.py`, `dates.py`, `validation.py`, `decisions.py`,
   `currency.py`) — exact cent parsing, calendar arithmetic, input
   validation, the guard-banded pass/fail rule and Decimal exchange-rate
   conversion. No I/O beyond the store.
3. **Persistence** (`store.py`, `schema.py`, `schema_foundation.py`,
   `schema_operations.py`, `schema_extensions.py`, `records.py`) — SQLite
   connection, append-only contiguous migrations (new migrations append to
   `schema_extensions.py`), `BEGIN IMMEDIATE` transactions (nested calls
   join the outer transaction), bound parameters only, `0600` database
   file, the audit trail writer, and shared record helpers
   (`get_record`, `list_filtered`, `insert_fields`, `update_fields`,
   status guards) behind a table allowlist.
4. **Domain rules** — one module per entity area, split at real seams
   when a module grows: jobs and measurement, certificates, billing and
   payments, scheduling and escalation, branches and transfers,
   proficiency testing, internal audit/CAPA and document control,
   technician certifications/training/authorizations, customer
   notifications, report snapshots, the customer portal pack and the
   instrument service timeline. Cross-entity gates (expired standards,
   open nonconformances, competency and authorization, double billing)
   are checked inside the write transaction.
5. **CLI** (`cli.py`, `cli_*.py`, `cli_common.py`, `render.py`) — parse,
   call, format. Shared leaf builders in `cli_common.py` keep every
   command's `--json`, `--actor`, pagination and table behaviour
   identical. Renderers never derive values; decisions and totals come
   from the domain.

Quantities are stored as canonical Decimal text; money is integer cents
with an invoice currency and dated exchange rates. Due dates are
derived from the last calibration plus the interval in calendar months
and stored only for set-based due queries. Notification batches are
exported, never sent; report snapshots freeze headline figures as JSON
for period comparison.
