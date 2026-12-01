"""HTTP reverse-proxy helpers with cookie rewriting for local 127.0.0.1 gateway."""

from __future__ import annotations

import re
from typing import Iterable

from fastapi import Request, Response

_HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
        "x-local-token",
    }
)
_DOMAIN_ATTR_RE = re.compile(r";\s*Domain=[^;]*", flags=re.IGNORECASE)
_SECURE_ATTR_RE = re.compile(r";\s*Secure(?=\s*;|\s*$)", flags=re.IGNORECASE)
_SAMESITE_NONE_RE = re.compile(r";\s*SameSite=None(?=\s*;|\s*$)", flags=re.IGNORECASE)


def build_upstream_headers(request: Request) -> list[tuple[str, str]]:
    """Copy request headers for upstream control-plane forwarding."""
    forwarded: list[tuple[str, str]] = []
    has_xhr = False
    for key, value in request.headers.raw:
        name = key.decode("latin-1").lower()
        if name in _HOP_BY_HOP_HEADERS:
            continue
        if name == "x-requested-with":
            has_xhr = True
        if name == "x-atp-client-mode" and value.decode("latin-1").strip().lower() == "client":
            forwarded.append((key.decode("latin-1"), "server"))
            continue
        forwarded.append((key.decode("latin-1"), value.decode("latin-1")))
    if not has_xhr and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        forwarded.append(("X-Requested-With", "XMLHttpRequest"))
    forwarded.append(("X-ATP-Desktop-Proxy", "1"))
    return forwarded


def rewrite_set_cookie_for_loopback(header_value: str) -> str:
    """Make upstream HTTPS/domain cookies accepted by ``http://127.0.0.1`` Electron views."""
    cleaned = _DOMAIN_ATTR_RE.sub("", header_value)
    cleaned = _SECURE_ATTR_RE.sub("", cleaned)
    cleaned = _SAMESITE_NONE_RE.sub("; SameSite=Lax", cleaned)
    return cleaned


def apply_upstream_response_headers(
    target: Response,
    raw_headers: Iterable[tuple[bytes, bytes]],
) -> None:
    """Copy upstream response headers safely, rewriting ``Set-Cookie`` for loopback."""
    for raw_key, raw_value in raw_headers:
        name = raw_key.decode("latin-1")
        lower = name.lower()
        if lower in _HOP_BY_HOP_HEADERS or lower == "content-encoding":
            continue
        value = raw_value.decode("latin-1")
        if lower == "set-cookie":
            target.headers.append("set-cookie", rewrite_set_cookie_for_loopback(value))
        else:
            target.headers.append(name, value)
