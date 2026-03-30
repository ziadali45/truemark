"""Public lookup rate limiting: window, block, recovery, reset."""

import pytest

from helpers import ACTOR
from truemark.certificates import issue_certificate
from truemark.errors import NotFoundError, RateLimitError, ValidationError
from truemark.specs import CalibrationJob
from truemark.store import Store
from truemark.verification_rate_limit import (
    guarded_public_lookup,
    lookup_source_stats,
    reset_lookup_source,
)

NOW = "2026-12-20T10:00:00"


@pytest.fixture()
def certificate(store: Store, completed_job: CalibrationJob) -> str:
    issue_certificate(
        store,
        actor=ACTOR,
        job_id=completed_job.id,
        number="CERT-2026-001",
        issued_on="2026-12-11",
    )
    return "CERT-2026-001"


def _lookup(store: Store, number: str, now: str = NOW, source: str = "203.0.113.7") -> str:
    found = guarded_public_lookup(
        store, source=source, number=number, now=now, limit=3, window_minutes=60
    )
    return found.verdict


def test_limit_blocks_fourth_attempt_and_names_retry(store: Store, certificate: str) -> None:
    assert _lookup(store, certificate) == "in_force"
    with pytest.raises(NotFoundError):
        _lookup(store, "CERT-NOPE", now="2026-12-20T10:05:00")
    assert _lookup(store, certificate, now="2026-12-20T10:10:00") == "in_force"
    with pytest.raises(RateLimitError, match="retry after 2026-12-20T11:00:00"):
        _lookup(store, certificate, now="2026-12-20T10:15:00")
    stats = lookup_source_stats(store, now="2026-12-20T10:15:00", limit=3)
    assert [(row.attempts_in_window, row.unknown_in_window) for row in stats] == [(3, 1)]
    assert stats[0].blocked_in_window == 1 and stats[0].blocked is True


def test_window_recovers_and_sources_are_independent(store: Store, certificate: str) -> None:
    for minute in ("00", "05", "10"):
        _lookup(store, certificate, now=f"2026-12-20T10:{minute}:00")
    assert _lookup(store, certificate, source="198.51.100.9") == "in_force"
    # Blocked attempts do not extend the window: oldest ages out.
    assert _lookup(store, certificate, now="2026-12-20T11:00:01") == "in_force"


def test_reset_clears_window_keeping_history(store: Store, certificate: str) -> None:
    for minute in ("00", "05", "10"):
        _lookup(store, certificate, now=f"2026-12-20T10:{minute}:00")
    reset = reset_lookup_source(
        store,
        actor=ACTOR,
        source="203.0.113.7",
        now="2026-12-20T10:20:00",
        reason="shared NAT at customer site",
    )
    assert reset.reset_by == ACTOR
    assert _lookup(store, certificate, now="2026-12-20T10:21:00") == "in_force"
    stats = lookup_source_stats(store, now="2026-12-20T10:21:00", limit=3)
    assert stats[0].attempts_in_window == 1 and stats[0].blocked is False


def test_refusals(store: Store, certificate: str) -> None:
    with pytest.raises(ValidationError, match="ISO datetime"):
        _lookup(store, certificate, now="next tuesday")
    with pytest.raises(ValidationError, match="limit must be"):
        guarded_public_lookup(store, source="s", number=certificate, now=NOW, limit=0)
    with pytest.raises(ValidationError, match="window_minutes must be 1-1440"):
        guarded_public_lookup(store, source="s", number=certificate, now=NOW, window_minutes=2000)
