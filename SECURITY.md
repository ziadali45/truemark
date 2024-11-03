# Security policy

Truemark is a local command-line tool over a single SQLite database
file. It makes no network calls, reads no environment variables and
has no runtime dependencies beyond the Python standard library.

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
