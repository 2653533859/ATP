"""Environment base URL normalization and relative URL resolution helpers."""

from __future__ import annotations

from urllib.parse import urlsplit


def normalize_base_url(value: str | None) -> str | None:
    """Validate and normalize an HTTP/HTTPS environment base URL without trailing slash."""
    if value is None:
        return None
    stripped = str(value).strip()
    if not stripped:
        return None
    parsed = urlsplit(stripped)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("测试地址必须是以 http:// 或 https:// 开头的完整 URL")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("测试地址不能包含内嵌用户名或密码")
    return stripped.rstrip("/")


def resolve_relative_url(raw_url: str, base_url: str | None) -> str:
    """Prefix leading-slash relative paths with ``base_url`` when available."""
    candidate = str(raw_url or "").strip()
    if not candidate:
        return candidate
    if candidate.startswith("/") and not candidate.startswith("//"):
        normalized_base = str(base_url or "").strip().rstrip("/")
        if normalized_base:
            return f"{normalized_base}{candidate}"
    return candidate
