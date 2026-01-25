"""Optional Sentry error tracking: capture, no-op and scrubbing."""

from collections.abc import Iterator
from typing import Any

import pytest
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from truemark import cli as cli_module
from truemark import error_tracking
from truemark.error_tracking import (
    capture_unhandled,
    error_tracking_enabled,
    flush_error_tracking,
    init_error_tracking,
    shutdown_error_tracking,
)
from truemark.errors import ValidationError

DSN = "https://publickey@o0.ingest.example.com/42"


class FakeTransport(Transport):
    """In-process transport: envelopes are kept, never sent."""

    def __init__(self) -> None:
        super().__init__()
        self.envelopes: list[Envelope] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        self.envelopes.append(envelope)

    def events(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for envelope in self.envelopes:
            for item in envelope.items:
                if item.type == "event" and item.payload.json is not None:
                    found.append(item.payload.json)
        return found


@pytest.fixture(autouse=True)
def _tracking_off(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.delenv(error_tracking.DSN_ENV, raising=False)
    monkeypatch.delenv(error_tracking.ENVIRONMENT_ENV, raising=False)
    yield
    shutdown_error_tracking()


def test_no_dsn_is_a_no_op() -> None:
    assert init_error_tracking() is False
    assert error_tracking_enabled() is False
    assert capture_unhandled(RuntimeError("boom"), command="job show") is None
    flush_error_tracking(timeout=0.1)  # must not raise while disabled


def test_blank_dsn_is_a_no_op() -> None:
    assert init_error_tracking("   ") is False
    assert error_tracking_enabled() is False


def test_capture_sends_scrubbed_event_with_command_tag() -> None:
    transport = FakeTransport()
    assert init_error_tracking(DSN, environment="lab-test", transport=transport) is True
    assert error_tracking_enabled() is True
    secret_local = "customer-code-must-not-leak"
    try:
        raise RuntimeError(f"gauge exploded near {secret_local}")
    except RuntimeError as error:
        event_id = capture_unhandled(error, command="job complete")
    flush_error_tracking(timeout=2.0)
    events = transport.events()
    assert len(events) == 1
    event = events[0]
    assert event_id == event["event_id"]
    assert event["environment"] == "lab-test"
    assert event["release"].startswith("truemark@")
    assert event["tags"] == {"command": "job complete", "error_code": "unhandled_error"}
    assert "user" not in event
    assert "server_name" not in event
    values = event["exception"]["values"]
    assert values[0]["type"] == "RuntimeError"
    frames = values[0]["stacktrace"]["frames"]
    assert frames, "stack trace is the point of the capture"
    assert all("vars" not in frame for frame in frames)


def test_dsn_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = FakeTransport()
    monkeypatch.setenv(error_tracking.DSN_ENV, DSN)
    monkeypatch.setenv(error_tracking.ENVIRONMENT_ENV, "staging")
    assert init_error_tracking(transport=transport) is True
    capture_unhandled(ValueError("bad gauge"), command="health")
    flush_error_tracking(timeout=2.0)
    events = transport.events()
    assert len(events) == 1
    assert events[0]["environment"] == "staging"
    assert events[0]["tags"]["command"] == "health"


@pytest.mark.parametrize(
    "dsn",
    [
        "not-a-dsn",
        "ftp://publickey@example.com/42",
        "https://example.com/42",
        "https://publickey@example.com/project",
        "https://publickey@example.com/",
    ],
)
def test_malformed_dsn_refused_without_echoing_it(dsn: str) -> None:
    with pytest.raises(ValidationError) as caught:
        init_error_tracking(dsn, transport=FakeTransport())
    assert "TRUEMARK_SENTRY_DSN" in str(caught.value)
    assert dsn not in str(caught.value)
    assert error_tracking_enabled() is False


def test_shutdown_disables_capture() -> None:
    transport = FakeTransport()
    assert init_error_tracking(DSN, transport=transport) is True
    shutdown_error_tracking()
    assert error_tracking_enabled() is False
    assert capture_unhandled(RuntimeError("boom"), command="health") is None
    assert transport.events() == []


def test_cli_crash_is_captured_and_typed_refusal_is_not(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    captured: list[tuple[str, str]] = []

    def record(error: BaseException, *, command: str) -> str:
        captured.append((type(error).__name__, command))
        return "event-1"

    monkeypatch.setattr(cli_module, "capture_unhandled", record)
    monkeypatch.setattr(cli_module, "flush_error_tracking", lambda: None)

    def explode(store: object) -> object:
        raise RuntimeError("health probe exploded")

    monkeypatch.setattr(cli_module, "check_health", explode)
    assert cli_module.main(["--db", ":memory:", "health"]) == 2
    capsys.readouterr()
    assert captured == [("RuntimeError", "health")]

    monkeypatch.undo()
    monkeypatch.setattr(cli_module, "capture_unhandled", record)
    # A typed refusal (missing job) is an ordinary answer: recorded
    # locally by the CLI, never sent to Sentry.
    assert cli_module.main(["--db", ":memory:", "job", "show", "99"]) == 2
    capsys.readouterr()
    assert captured == [("RuntimeError", "health")]


def test_cli_malformed_dsn_refuses_to_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(error_tracking.DSN_ENV, "https://example.com/nope")
    assert cli_module.main(["--db", ":memory:", "health"]) == 2
    err = capsys.readouterr().err
    assert "TRUEMARK_SENTRY_DSN" in err
    assert "example.com/nope" not in err
