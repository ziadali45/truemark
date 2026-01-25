# Security policy

Truemark is a local command-line tool over a single SQLite database
file. It makes no network calls unless the operator opts in to
Sentry error tracking (below). Its runtime dependencies are
structlog, for structured logging, and sentry-sdk, for that
optional error tracking. It reads only the `TRUEMARK_DB`,
`TRUEMARK_LOG_LEVEL`, `TRUEMARK_LOG_FILE`,
`TRUEMARK_AUDIT_SIGNING_KEY`, `TRUEMARK_SENTRY_DSN` and
`TRUEMARK_SENTRY_ENVIRONMENT` environment variables; the signing
key is never stored.

Error tracking is off by default. Setting `TRUEMARK_SENTRY_DSN`
to a Sentry project DSN sends unhandled CLI exceptions — type,
message and stack trace, tagged with the command — to that
project. Typed refusals are not sent. Stack-frame local
variables, user identity and the host name are stripped before
sending. A malformed DSN refuses to run rather than silently
disabling the tracking the operator configured.

## Trust boundary

The database file is the trust boundary. `--actor` is attribution for
the audit trail, not authentication: anyone who can run the CLI
against the database file can act as any actor. Protect the file (and
its backups and exports, which are written `0600`) with operating
system permissions. See `docs/security.md` for the full model.

## Reporting a vulnerability

Please report suspected vulnerabilities privately to the maintainer
rather than opening a public issue, with:

- the Truemark version (`truemark --version`) and Python version;
- a minimal reproduction against a throwaway database;
- the impact you believe it has on calibration records.

You should receive an acknowledgement within a few working days.
Please do not include real customer calibration data in a report.

## Supported versions

Only the latest tagged release receives security fixes. There is no
server component to patch; upgrading is reinstalling the package and
opening the existing database, which migrates forward in place.
