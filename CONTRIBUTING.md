# Contributing

## Setup

```sh
pip install uv
uv sync --locked --extra dev
```

`uv.lock` is the recognised lockfile: it pins the exact development
tool versions (including transitive packages, per platform and
Python version) and CI installs with `uv sync --locked --extra dev`
on every matrix leg. The one runtime dependency is structlog
(structured logging); the `dev`
extra in `pyproject.toml` declares the tool ranges the lock
resolves. Regenerate the lock with `uv lock` after changing those
ranges, and commit the result. `requirements-dev.lock` is kept as
the pip-audit input for the dependency audit step.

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
