# Contributing

## Setup

```sh
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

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
