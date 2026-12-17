import socket

import pytest

from app.core.config import settings
from app.core.url_security import normalize_http_url, validate_http_url_syntax, validate_public_http_url


def test_public_url_rejects_hostname_resolving_to_private_address(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.8", 0))],
    )

    with pytest.raises(ValueError, match="内网"):
        validate_public_http_url("https://internal.example.test/path")


def test_public_url_accepts_globally_routable_address(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))],
    )

    assert validate_public_http_url("https://example.com/path") == "https://example.com/path"


def test_private_networks_allowed_when_toggle_enabled(monkeypatch):
    monkeypatch.setattr(settings, "OUTBOUND_ALLOW_PRIVATE_NETWORKS", True)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, *_args, **_kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.151", 0))],
    )

    assert validate_public_http_url("https://192.168.1.151:8195/login") == "https://192.168.1.151:8195/login"
    assert validate_http_url_syntax("http://localhost:8080/health") == "http://localhost:8080/health"

    with pytest.raises(ValueError, match="http 或 https"):
        validate_http_url_syntax("ftp://192.168.1.151/file")
    with pytest.raises(ValueError, match="用户名或密码"):
        validate_http_url_syntax("http://user:pass@192.168.1.151/")


def test_normalize_http_url_fixes_duplicate_or_malformed_schemes():
    assert normalize_http_url("https://https//192.168.1.151:8195/") == "https://192.168.1.151:8195/"
    assert normalize_http_url("https//192.168.1.151:8195/login") == "https://192.168.1.151:8195/login"
    assert (
        normalize_http_url("  http://https://example.com/a?next=https://b.com ")
        == "https://example.com/a?next=https://b.com"
    )
    assert normalize_http_url("ftp://192.168.1.151/file") == "ftp://192.168.1.151/file"
    assert validate_http_url_syntax("https://https//example.com/login") == "https://example.com/login"
    with pytest.raises(ValueError, match="http 或 https"):
        validate_http_url_syntax("https:///missing-host")
