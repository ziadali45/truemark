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
- Truemark makes no network calls unless the operator opts in to
  Sentry error tracking. It reads optional operator environment
  variables — `TRUEMARK_DB`, `TRUEMARK_LOG_LEVEL`,
  `TRUEMARK_LOG_FILE`, the two signing keys below and
  `TRUEMARK_SENTRY_DSN` / `TRUEMARK_SENTRY_ENVIRONMENT` — and
  nothing else. With no DSN set, data leaves the machine only if
  the operator copies the database file. With a DSN set, unhandled
  CLI exceptions (type, message, stack trace, command tag) are
  sent to that Sentry project; typed refusals are not sent, and
  stack-frame locals, user identity and host name are stripped
  before sending. A malformed DSN is refused at startup.
- Invalid input fails loudly with a stable error code; nothing is silently
  clamped, defaulted or skipped. Exit codes: 0 answered, 1 negative or
  partial answer, 2 unusable input or environment.
- Certificate verification codes are a deterministic integrity check
  over the printed certificate fields, not a secret and not
  authentication: anyone holding the certificate can recompute the
  code. They detect transcription errors and mismatched reprints;
  they do not prove who issued the certificate. Revoked,
  superseded and void certificates report their status on verify.
- Certificate signatures are the authenticated counterpart.
  `certificate sign` seals a hash of the full certificate payload
  — identity, result, decision rule, frozen uncertainty snapshot
  and the amendment link to its predecessor — with HMAC-SHA256
  under `TRUEMARK_CERTIFICATE_SIGNING_KEY`, read from the
  environment only and never stored in the database; the row
  keeps a short key fingerprint so rotation is recognisable.
  Signing refuses without a key of at least 16 characters, and
  void or already-signed certificates cannot be signed.
  `certificate signature` and `certificate signature-chain`
  recompute the payload from the live record, so any later edit
  to a certificate, its budget snapshot or an earlier chain link
  reports `tampered`; a seal made under a different key reports
  `unverifiable` (hash chain intact), and unsigned links report
  `unsigned`. `certificate signature-summary` shows signing
  coverage, including current certificates still unsigned.
  Whoever holds the key can forge a seal, so protect it like the
  database file; rotating it leaves old seals unverifiable rather
  than invalid, which is why the fingerprint is recorded.
