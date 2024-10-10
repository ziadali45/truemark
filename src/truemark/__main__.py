"""Allow ``python -m truemark`` as an entry point."""

from truemark.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
