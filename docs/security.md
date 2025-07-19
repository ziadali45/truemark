# Security and data handling

- The database file is created with `0600` permissions and tightened to
  `0600` on open if it already exists with wider permissions.
- Every mutation requires a non-blank `--actor` and writes an audit entry
  in the same transaction as the change. The optional actor registry
  (`docs/actors.md`) enforces registered, active actors, roles and
  segregation of duties once in use. It is still not authentication:
  anyone who can run the CLI against the database file can claim any
  registered actor code. Protect the file with operating system
  permissions.
- All SQL values are bound parameters; `IN` lists are bound as one JSON
  parameter via `json_each`. No user input is interpolated into SQL text.
- Money is parsed with `Decimal` and fractional cents are refused.
  Measurement quantities are exact Decimals, never floats.
- Truemark makes no network calls. It reads three optional operator
  environment variables — `TRUEMARK_DB`, `TRUEMARK_LOG_LEVEL`,
  `TRUEMARK_LOG_FILE` — and nothing else. Data leaves the machine only
  if the operator copies the database file.
- Invalid input fails loudly with a stable error code; nothing is silently
  clamped, defaulted or skipped. Exit codes: 0 answered, 1 negative or
  partial answer, 2 unusable input or environment.
- Certificate verification codes are a deterministic integrity check
  over the printed certificate fields, not a secret and not
  authentication: anyone holding the certificate can recompute the
  code. They detect transcription errors and mismatched reprints;
  they do not prove who issued the certificate. Revoked,
  superseded and void certificates report their status on verify.
