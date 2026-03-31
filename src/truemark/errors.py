"""Typed errors with stable codes.

Exit-code contract used across the whole CLI:
0 = answered, 1 = negative or partial answer, 2 = unusable input/environment.
Each error carries the exit code the CLI must return for it, so callers never
guess from message text.
"""


class TruemarkError(Exception):
    """Base error. ``code`` is stable for scripts; ``exit_code`` is 1 or 2."""

    code = "truemark_error"
    exit_code = 2

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationError(TruemarkError):
    code = "validation_error"
    exit_code = 2


class NotFoundError(TruemarkError):
    code = "not_found"
    exit_code = 2


class ConflictError(TruemarkError):
    """A uniqueness or state conflict with existing data."""

    code = "conflict"
    exit_code = 1


class BlockedError(TruemarkError):
    """A legitimate request refused by a domain rule (negative answer)."""

    code = "blocked"
    exit_code = 1


class InvalidTransitionError(BlockedError):
    code = "invalid_transition"


class ExpiredStandardError(BlockedError):
    code = "standard_expired"


class OpenNonconformanceError(BlockedError):
    code = "open_nonconformance"


class CompetencyError(BlockedError):
    """Technician competency below what the job's procedure requires."""

    code = "competency"


class ChecklistIncompleteError(BlockedError):
    """Required execution-checklist steps unsigned or failed."""

    code = "checklist_incomplete"


class RateLimitError(BlockedError):
    """A public surface refusing a source that exceeded its window."""

    code = "rate_limited"


class EntryRuleError(ValidationError):
    """A measurement reading refused by its parameter entry rule."""

    code = "entry_rule_violation"


class DatabaseError(TruemarkError):
    code = "database_error"
    exit_code = 2


class InternalError(TruemarkError):
    """An unexpected failure the domain did not anticipate.

    Raised only at the CLI top level, wrapping whatever escaped a
    handler, so an unhandled exception still leaves through the
    same typed exit path (stable code, exit 2, recorded in the
    error log) instead of a bare traceback.
    """

    code = "unhandled_error"
    exit_code = 2


class PartialError(TruemarkError):
    """A partial answer: some work landed, some was refused.

    Carries the machine-readable report and its text rendering so the CLI
    can print both (report on stdout, summary on stderr) and exit 1 instead
    of presenting a partial result as success.
    """

    code = "partial"
    exit_code = 1

    def __init__(self, message: str, *, payload: object, text: str) -> None:
        super().__init__(message)
        self.payload = payload
        self.text = text
