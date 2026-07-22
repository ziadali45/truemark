"""Producer-spec parsing: the leaf mini-language, checked early.

A spec string names the kwargs a leaf passes its domain
function. Parsing and signature-checking happen once at
registration, so a mistyped token or a renamed domain
parameter fails at startup instead of when a user runs
that leaf.
"""

import inspect
import re
from collections.abc import Callable
from typing import Any, NamedTuple


class ProducerToken(NamedTuple):
    """One parsed producer-spec token, checked at registration."""

    kwarg: str
    attr: str
    constant: Any = None
    fallback: str = ""
    convert: str = ""
    optional: bool = False


_TOKEN = re.compile(
    r"^(?P<kwarg>[a-z_][a-z0-9_]*)"
    r"(?::(?P<attr>[a-z_][a-z0-9_]*))?"
    r"(?P<suffix>\$[?]?|#[?]?|[?@!])?"
    r"(?:~(?P<fallback>[A-Za-z0-9_.\-]+))?$"
)
_CONSTANT = re.compile(r"^(?P<kwarg>[a-z_][a-z0-9_]*)=(?P<value>[A-Za-z0-9_.\-]+)$")


def parse_producer_spec(spec: str) -> tuple[ProducerToken, ...]:
    """Parse and validate a producer spec once, at registration.

    The spec mini-language used to be re-read on every call with
    no checking, so a mistyped token failed only when a user ran
    that leaf; duplicate kwargs would silently overwrite each other.
    """
    tokens: list[ProducerToken] = []
    seen: set[str] = set()
    for raw in spec.split():
        constant_match = _CONSTANT.match(raw)
        if constant_match is not None:
            kwarg = constant_match.group("kwarg")
            value = constant_match.group("value")
            token = ProducerToken(
                kwarg=kwarg,
                attr="",
                constant={"true": True, "false": False}.get(value, value),
            )
        else:
            match = _TOKEN.match(raw)
            if match is None:
                raise ValueError(f"invalid producer spec token: {raw!r} in {spec!r}")
            suffix = match.group("suffix") or ""
            convert = suffix[0] if suffix[:1] in ("$", "#", "@", "!") else ""
            token = ProducerToken(
                kwarg=match.group("kwarg"),
                attr=match.group("attr") or match.group("kwarg"),
                fallback=match.group("fallback") or "",
                convert=convert,
                optional=suffix.endswith("?"),
            )
            if convert and token.fallback and not token.fallback.lstrip("-").isdigit():
                raise ValueError(f"producer token {raw!r} needs a numeric fallback")
        if token.kwarg in seen:
            raise ValueError(f"duplicate producer kwarg {token.kwarg!r} in {spec!r}")
        seen.add(token.kwarg)
        tokens.append(token)
    return tuple(tokens)


def check_spec_against_signature(
    fn: Callable[..., Any], tokens: tuple[ProducerToken, ...], spec: str
) -> None:
    """Refuse spec kwargs the target function does not accept.

    The spec is a string, so the type checker cannot see a renamed
    domain parameter drift from its leaf; this check restores that.
    """
    try:
        parameters = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        return
    accepted = {
        name
        for name, parameter in parameters.items()
        if parameter.kind
        in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    accepted.discard("store")
    for token in tokens:
        if token.kwarg not in accepted:
            name = getattr(fn, "__qualname__", repr(fn))
            raise ValueError(f"producer spec {spec!r}: {name} takes no {token.kwarg!r}")
