"""Server Web SSRF policy rejects loopback targets."""

import pytest

from app.services import web_network_guard


def test_server_profile_still_rejects_loopback() -> None:
    with pytest.raises(ValueError):
        web_network_guard.validate_browser_request_url("http://127.0.0.1:8001/health")
