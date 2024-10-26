# Contributing

## Setup

```sh
python -m venv .venv
.venv/bin/pip install -r requirements-dev.lock
.venv/bin/pip install -e . --no-deps
```

`requirements-dev.lock` pins the exact development tool versions used
by the quality gate (Python 3.12 on Linux, including transitive
packages). On other platforms or Python versions, install the `dev`
extra ranges instead: `.venv/bin/pip install -e ".[dev]"`.

## Checks (all must pass)

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy src/truemark
python scripts/check_duplication.py
coverage run -m pytest
coverage report
```

## Conventions

- One logical change per commit, conventional-commit prefixes, tests green
  at every commit.
- Behaviour tests assert exact values, error codes and exit codes through
  the real entry point; no shape-only tests.
- Schema changes are new append-only migrations; never edit a released
  migration.
- Duplication and coverage ceilings only ratchet in the stricter direction.
- English only in code, comments, documentation and commit messages.
