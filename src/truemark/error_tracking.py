"""Optional external error tracking through Sentry.

Truemark makes no network calls unless the operator opts in by
setting ``TRUEMARK_SENTRY_DSN``. With no DSN every function here
is a no-op and the local database error log (``error_events``)
remains the only record of a failure. With a DSN, unhandled CLI
exceptions are captured and sent to that Sentry project, tagged
with the command that crashed, so a lab running several stations
sees crashes centrally instead of discovering them in one
station's database weeks later.

Only unhandled exceptions are sent. Typed ``TruemarkError``
refusals are ordinary negative answers (a blocked certificate, a
validation refusal), already counted in the local log; sending
them would bury real defects in operator noise.

Events are scrubbed before they leave the machine: stack-frame
local variables, the user block and the server name are removed,
because frame locals in this codebase routinely hold customer
codes, actor names and database paths. The exception type,
message and stack trace are what triage needs.
"""

import os
from typing import Any
from urllib.parse import urlparse

import sentry_sdk
from sentry_sdk.transport import Transport
from sentry_sdk.types import Event

from truemark import __version__
from truemark.errors import ValidationError

DSN_ENV = "TRUEMARK_SENTRY_DSN"
ENVIRONMENT_ENV = "TRUEMARK_SENTRY_ENVIRONMENT"
_enabled = False


def _validate_dsn(dsn: str) -> str:
    """Refuse a malformed DSN loudly instead of silently not sending.

    A typo'd DSN that quietly disabled tracking would look exactly
    like a healthy, crash-free lab, so the shape is checked here:
    http(s) scheme, a public key, a host and a numeric project id.
    The DSN itself is never echoed into the error message.
    """
    parsed = urlparse(dsn)
    project = parsed.path.strip("/")
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.username
        or not parsed.hostname
        or not project.isdigit()
    ):
        raise ValidationError(
            f"{DSN_ENV} is not a valid Sentry DSN "
            "(expected https://<public-key>@<host>/<project-id>)"
        )
    return dsn


def _scrub_event(event: Event, _hint: dict[str, Any]) -> Event:
    """Strip frame locals, user identity and host name from an event."""
    event.pop("user", None)
    event.pop("server_name", None)
    exception = event.get("exception") or {}
    for value in exception.get("values") or []:
        stacktrace = value.get("stacktrace") or {}
        for frame in stacktrace.get("frames") or []:
            frame.pop("vars", None)
    return event


def init_error_tracking(
    dsn: str | None = None,
    *,
    environment: str | None = None,
    transport: Transport | None = None,
) -> bool:
    """Initialise Sentry when a DSN is configured; return enabled.

    ``dsn`` defaults to the ``TRUEMARK_SENTRY_DSN`` environment
    variable. Blank means the operator has not opted in: nothing
    is initialised and ``False`` is returned. ``transport`` exists
    so tests can capture envelopes in-process instead of sending
    them over the network.
    """
    global _enabled
    configured = (dsn if dsn is not None else os.environ.get(DSN_ENV, "")).strip()
    if not configured:
        _enabled = False
        return False
    sentry_sdk.init(
        dsn=_validate_dsn(configured),
        environment=environment or os.environ.get(ENVIRONMENT_ENV) or "production",
        release=f"truemark@{__version__}",
        max_breadcrumbs=0,
        default_integrations=False,
        auto_session_tracking=False,
        before_send=_scrub_event,
        transport=transport,
    )
    _enabled = True
    return True


def error_tracking_enabled() -> bool:
    """Whether a DSN was configured at initialisation time."""
    return _enabled


def capture_unhandled(error: BaseException, *, command: str) -> str | None:
    """Send one unhandled exception to Sentry; return its event id.

    A no-op returning ``None`` when tracking is disabled, so the
    CLI error path calls this unconditionally. The command label
    is a tag; the actor is deliberately not attached, matching the
    scrub policy above.
    """
    if not _enabled:
        return None
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("command", command)
        scope.set_tag("error_code", "unhandled_error")
        event_id = sentry_sdk.capture_exception(error)
    return str(event_id) if event_id else None


def flush_error_tracking(timeout: float = 2.0) -> None:
    """Wait briefly for queued events; the CLI is short-lived."""
    if _enabled:
        sentry_sdk.flush(timeout=timeout)


def shutdown_error_tracking() -> None:
    """Disable tracking and close the client (tests, embedding)."""
    global _enabled
    if _enabled:
        sentry_sdk.get_client().close()
    _enabled = False
