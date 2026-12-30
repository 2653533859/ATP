"""The installed gateway must recover a broken read without replaying actions."""

from __future__ import annotations

import asyncio
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
from fastapi.testclient import TestClient

from desktop.gateway import GatewayConfig, create_gateway_app

_STATE = "/api/v1/execution-groups/suite/49"
_OVERVIEW = "/api/v1/workbench/overview"


def _gateway(tmp_path: Path, handler=None, *, server_url: str = "https://control.example.test"):
    config = GatewayConfig(
        client_id="proxy-test",
        machine_name="test",
        platform="win32",
        server_url=server_url,
        local_token="",
        config_path=tmp_path / "config.json",
        outbox_db_path=tmp_path / "outbox.db",
    )
    transport = httpx.MockTransport(handler) if handler is not None else None
    return create_gateway_app(config, remote_transport=transport, enable_background_loop=False)


def _client(app):
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.parametrize(
    "mime",
    [
        "application/json",
        "text/html; charset=GB18030",
        "text/plain",
        "application/pdf",
        "application/zip",
        "text/event-stream",
        "text/event-stream; charset=utf-8",
    ],
)
def test_proxy_preserves_exactly_one_content_type_and_all_cookies(tmp_path: Path, mime: str):
    def handler(request):
        return httpx.Response(
            200,
            headers=[
                ("Content-Type", mime),
                ("Set-Cookie", "a=x; Domain=example.test; Secure; HttpOnly"),
                ("Set-Cookie", "b=y; Secure; SameSite=None"),
                ("Cache-Control", "no-cache"),
            ],
            content=b"data: ready\n\n",
        )

    with _client(_gateway(tmp_path, handler)) as client:
        r = client.get(_STATE)
        assert r.status_code == 200
        assert r.headers.get_list("content-type") == [mime]
        assert r.headers.get_list("set-cookie") == ["a=x; HttpOnly", "b=y; SameSite=Lax"]
        assert r.headers["cache-control"] == "no-cache"
        assert r.content == b"data: ready\n\n"


def test_proxy_handles_missing_or_repeated_type(tmp_path: Path):
    def handler(request):
        if request.url.path == _STATE:
            return httpx.Response(204)
        return httpx.Response(200, headers=[("Content-Type", "image/png"), ("content-type", "image/png")], content=b"x")

    with _client(_gateway(tmp_path, handler)) as client:
        assert "content-type" not in client.get(_STATE).headers
        assert client.get(_OVERVIEW).headers.get_list("content-type") == ["image/png"]


@pytest.mark.parametrize("partial_body", [False, True])
def test_broken_keepalive_over_tcp_is_retried_before_delivery(tmp_path: Path, partial_body: bool):
    connections = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            connections.append(self.client_address)
            if len(connections) == 2:
                self.close_connection = True
                if partial_body:
                    self.send_response(200)
                    self.send_header("Content-Length", "100")
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    self.wfile.write(b"incomplete")
                return
            body = b'{"ready":true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            app = _gateway(tmp_path, server_url=f"http://127.0.0.1:{server.server_port}")
            with _client(app) as client:
                assert client.get(_STATE).is_success
                response = client.get(_OVERVIEW)
                assert response.status_code == 200
                assert response.headers.get_list("content-type") == ["application/json"]
                assert response.json() == {"ready": True}
                assert len(connections) == 3
                assert connections[0] == connections[1] != connections[2]
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize(
    ("method", "failure"),
    [("GET", httpx.RemoteProtocolError), ("GET", httpx.ReadError), ("HEAD", httpx.ConnectError)],
)
def test_transient_disconnect_uses_new_pool_and_same_request(tmp_path: Path, method, failure, caplog):
    seen = []
    pools = []

    def handler(request):
        seen.append(
            (request.method, str(request.url), request.headers.get("cookie"), request.headers["x-atp-client-mode"])
        )
        pools.append(app.state.sync_service._shared_client)
        if len(seen) == 1:
            raise failure("sensitive-fault-detail", request=request)
        return httpx.Response(200, json={"status": "cancelled"})

    app = _gateway(tmp_path, handler)
    with _client(app) as client, caplog.at_level(logging.WARNING, logger="desktop.gateway"):
        response = client.request(
            method, _STATE + "?probe=sensitive-query", headers={"Cookie": "test=x", "X-ATP-Client-Mode": "client"}
        )
        assert response.status_code == 200
        assert len(seen) == 2 and seen[0] == seen[1]
        assert seen[1][2:] == ("test=x", "server")
        assert pools[0] is not pools[1] and pools[0].is_closed and not pools[1].is_closed
        assert app.state.sync_service._client_refs == {}
        records = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("desktop.gateway"))
        assert failure.__name__ in records
        assert not any(s in records for s in ("sensitive-query", "sensitive-fault-detail", "test=x"))


def test_incomplete_response_is_discarded_before_retry(tmp_path: Path):
    attempts = []
    closed = []

    class Interrupted(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"partial"
            raise httpx.RemoteProtocolError("truncated")

        async def aclose(self):
            closed.append(True)

    def handler(request):
        attempts.append(request)
        if len(attempts) == 1:
            return httpx.Response(200, headers={"Set-Cookie": "abandoned=yes"}, stream=Interrupted())
        assert closed and "cookie" not in request.headers
        return httpx.Response(200, json={"active": 0})

    app = _gateway(tmp_path, handler)
    with _client(app) as client:
        r = client.get(_OVERVIEW)
        assert r.status_code == 200 and r.json() == {"active": 0}
        assert len(attempts) == 2 and "set-cookie" not in r.headers
        assert not app.state.sync_service._session_cookies


@pytest.mark.parametrize(
    ("method", "path", "body", "accept"),
    [
        ("POST", _STATE + "/cancel", b"{}", "application/json"),
        ("PUT", _STATE, b"", "*/*"),
        ("PATCH", _STATE, b"", "*/*"),
        ("DELETE", _STATE, b"", "*/*"),
        ("GET", _STATE, b"payload", "*/*"),
        ("GET", _STATE, b"", "text/event-stream"),
        ("GET", _STATE + "/stream", b"", "*/*"),
    ],
)
def test_gateway_does_not_replay_actions_or_streams(tmp_path: Path, method, path, body, accept):
    calls = []

    def handler(request):
        calls.append(request.method)
        raise httpx.WriteError("private transport details", request=request)

    with _client(_gateway(tmp_path, handler)) as client:
        r = client.request(method, path, content=body, headers={"accept": accept})
        assert r.status_code == 502 and "upstream_unreachable" in r.text
        assert "private transport details" not in r.text
        assert calls == [method]


def test_gateway_returns_real_upstream_error_without_retry(tmp_path: Path):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(502, json={"detail": "from upstream"})

    with _client(_gateway(tmp_path, handler)) as client:
        r = client.get(_OVERVIEW)
        assert r.status_code == 502 and r.json() == {"detail": "from upstream"}
        assert len(calls) == 1


def test_no_retry_to_changed_server(tmp_path: Path):
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        app.state.gateway_config.server_url = "https://second.example.test"
        raise httpx.ReadError("offline")

    app = _gateway(tmp_path, handler)
    with _client(app) as client:
        assert client.get(_OVERVIEW).status_code == 502
        assert hosts == ["control.example.test"]


def test_retry_limit_and_recovery_after_outage(tmp_path: Path, monkeypatch):
    from desktop.gateway import proxy

    monkeypatch.setattr(proxy, "_RECONNECT_DELAYS", (0.0, 0.0))
    attempts = []

    def handler(request):
        attempts.append(request)
        if len(attempts) <= 3:
            raise httpx.ConnectError("offline")
        return httpx.Response(200, json={"active": 0})

    app = _gateway(tmp_path, handler)
    with _client(app) as client:
        r = client.get(_OVERVIEW)
        assert r.status_code == 502 and len(attempts) == 3
        assert r.headers["x-atp-gateway-error"] == "ConnectError"
        assert r.headers["x-atp-gateway-attempts"] == "3"
        assert not app.state.sync_service._client_refs
        assert not app.state.sync_service._retired_clients
        assert client.get(_OVERVIEW).json() == {"active": 0}
        assert len(attempts) == 4


@pytest.mark.parametrize("failure", [httpx.ReadTimeout, httpx.PoolTimeout, httpx.DecodingError])
def test_slow_or_invalid_responses_are_not_replayed(tmp_path: Path, failure):
    def handler(request):
        raise failure("not a disconnect")

    with _client(_gateway(tmp_path, handler)) as client:
        r = client.get(_OVERVIEW)
        assert r.status_code == 502
        assert r.headers["x-atp-gateway-attempts"] == "1"


def test_late_disconnect_cannot_retire_a_new_pool(tmp_path: Path):
    async def run():
        started = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def handler(request):
            path = request.url.path
            calls.append(path)
            if calls.count(path) == 1:
                if path == _STATE:
                    started.set()
                    await release.wait()
                raise httpx.ReadError("reset")
            return httpx.Response(200, json={"ok": True})

        app = _gateway(tmp_path, handler)
        service = app.state.sync_service
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://127.0.0.1") as client,
        ):
            pending = asyncio.create_task(client.get(_STATE))
            try:
                await asyncio.wait_for(started.wait(), timeout=3)
                old = service._shared_client
                assert (await client.get(_OVERVIEW)).status_code == 200
                new = service._shared_client
                assert old is not new and not old.is_closed and not new.is_closed
            finally:
                release.set()
            assert (await pending).status_code == 200
            assert old.is_closed and not new.is_closed and service._shared_client is new
            assert calls.count(_STATE) == calls.count(_OVERVIEW) == 2
            assert not service._client_refs and not service._retired_clients

    asyncio.run(run())


def test_retry_is_cancelled_when_destination_changes_during_backoff(tmp_path: Path):
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        asyncio.get_running_loop().call_soon(
            setattr, app.state.gateway_config, "server_url", "https://second.example.test"
        )
        raise httpx.ConnectError("offline")

    app = _gateway(tmp_path, handler)
    with _client(app) as client:
        r = client.get(_STATE, headers={"Cookie": "session=test"})
        assert r.status_code == 502 and "upstream_changed" in r.text
        assert hosts == ["control.example.test"]
