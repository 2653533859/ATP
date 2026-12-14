"""Standalone tests for atp_device_engine mirror/Scrcpy and desktop/gateway proxy+interception."""

from __future__ import annotations

import json
import queue
import threading
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from atp_device_engine import (
    AdbDriver,
    DeviceInfo,
    ScrcpyClientStream,
    ScrcpyDeviceStreamState,
    capture_screenshot,
    inspect_ui_anchors,
    inspect_ui_hierarchy,
    inspect_ui_target,
    list_packages,
    resolve_scrcpy_server_jar,
)
from atp_device_engine.scrcpy import (
    ScrcpyClientQueue,
    build_keycode_control_packet,
    build_text_control_packet,
    build_touch_control_packet,
)
from desktop.gateway import GatewayConfig, create_gateway_app

SAMPLE_XML = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node index="0" text="" resource-id="" class="android.widget.FrameLayout" package="com.demo.app" bounds="[0,0][1080,2400]" visible-to-user="true">
    <node index="1" text="立即登录" resource-id="com.demo.app:id/login_btn" class="android.widget.Button" package="com.demo.app" clickable="true" enabled="true" bounds="[100,1200][980,1360]" visible-to-user="true" />
    <node index="2" text="12:45" resource-id="" class="android.widget.TextView" package="com.android.systemui" clickable="false" enabled="true" bounds="[10,10][120,60]" visible-to-user="true" />
  </node>
</hierarchy>
"""


class FakeAdbDriver(AdbDriver):
    def __init__(self, devices: list[DeviceInfo] | None = None) -> None:
        super().__init__(adb_binary="/usr/bin/adb")
        self._fake_devices = devices or [
            DeviceInfo(serial="USB-SERIAL-001", status="device", model="Pixel 9", brand="Google", os_version="15")
        ]
        self.commands: list[tuple[str, ...]] = []

    def scan_devices(self) -> list[DeviceInfo]:
        return list(self._fake_devices)

    def run(self, *args: str, timeout: int = 10) -> str | None:
        self.commands.append(args)
        joined = " ".join(args)
        if "uiautomator dump" in joined:
            return "UI hierchary dumped to: /sdcard/atp-ui-hierarchy.xml"
        if "cat /sdcard/atp-ui-hierarchy.xml" in joined:
            return SAMPLE_XML
        if "pm list packages" in joined:
            return "package:com.demo.app\npackage:com.android.settings\n"
        if "dumpsys window displays" in joined:
            return "mCurrentFocus=Window{123 u0 com.demo.app/.LoginActivity}"
        return "ok"

    def run_bytes(self, *args: str, timeout: int = 10) -> bytes | None:
        self.commands.append(args)
        if "screencap" in args:
            return b"\x89PNG\r\n\x1a\nFAKE_LOCAL_SCREENSHOT"
        return b""


class FakeScrcpyManager:
    def __init__(self) -> None:
        self.touches: list[tuple[str, int, int, int]] = []
        self.keys: list[tuple[str, int]] = []
        self.texts: list[tuple[str, str]] = []
        self.touch_event = threading.Event()
        self.cleaned = False

    def create_client_stream(self, serial: str, *, force_restart: bool = False, timeout: float = 12.0):
        state = ScrcpyDeviceStreamState(serial=serial, local_port=27299)
        state.device_name = "Pixel 9"
        state.screen_width = 1080
        state.screen_height = 2400
        state.running = True
        state.ready = True
        q = ScrcpyClientQueue()
        q.queue.put_nowait(b"\x00\x00\x00\x01\x67sps_fake")
        return ScrcpyClientStream(state, q)

    def send_touch_event(self, serial: str, action: int, x: int, y: int, width=None, height=None) -> None:
        self.touches.append((serial, action, x, y))
        self.touch_event.set()

    def send_key_event(self, serial: str, keycode: int) -> None:
        self.keys.append((serial, keycode))

    def send_text_event(self, serial: str, text: str) -> None:
        self.texts.append((serial, text))

    def cleanup_all(self) -> None:
        self.cleaned = True


def test_engine_mirror_and_scrcpy_packet_helpers() -> None:
    driver = FakeAdbDriver()
    captured = capture_screenshot(driver, "USB-SERIAL-001")
    assert captured == (b"\x89PNG\r\n\x1a\nFAKE_LOCAL_SCREENSHOT", "image/png")

    target = inspect_ui_target(driver, "USB-SERIAL-001", 200, 1250)
    assert target["target"]["resourceId"] == "com.demo.app:id/login_btn"

    anchors = inspect_ui_anchors(driver, "USB-SERIAL-001")
    assert anchors["anchors"]["text"] == "立即登录"
    assert anchors["anchors"]["packageName"] == "com.demo.app"

    hierarchy = inspect_ui_hierarchy(driver, "USB-SERIAL-001")
    assert len(hierarchy["nodes"]) == 3

    pkgs = list_packages(driver, "USB-SERIAL-001")
    assert pkgs is not None
    assert pkgs["current_package"] == "com.demo.app"
    assert pkgs["packages"][0] == "com.demo.app"

    assert len(build_touch_control_packet(0, 100, 200, 1080, 2400)) == 32
    assert len(build_keycode_control_packet(0, 3)) == 14
    assert build_text_control_packet("hi").endswith(b"hi")
    assert resolve_scrcpy_server_jar() is not None

    q = ScrcpyClientQueue(maxsize=2)
    assert q.offer(b"\x00\x00\x00\x01\x41p_frame", {1}) is True
    assert q.offer(b"\x00\x00\x00\x01\x41p_frame2", {1}) is True
    assert q.offer(b"\x00\x00\x00\x01\x41p_frame3", {1}) is False
    assert q.awaiting_keyframe is True
    while True:
        try:
            q.queue.get_nowait()
        except queue.Empty:
            break
    assert q.offer(b"\x00\x00\x00\x01\x65idr", {5}, init_packets=[b"\x00\x00\x00\x01\x67sps"]) is True


def test_desktop_gateway_local_interception_and_reverse_proxy(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>ATP SPA</body></html>", encoding="utf-8")

    remote_calls: list[tuple[str, str]] = []

    def _remote_handler(request: httpx.Request) -> httpx.Response:
        remote_calls.append((request.method, request.url.path))
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(
                200,
                json={"access_token": "cookie-mode", "user": {"id": 1, "username": "alice"}},
                headers={
                    "Set-Cookie": "access_token=abc123; Path=/; Domain=atp.example.com; HttpOnly; Secure; SameSite=None"
                },
            )
        if request.url.path == "/api/v1/client-devices/register":
            return httpx.Response(
                200,
                json={
                    "node": {"client_id": "desktop-test-1", "status": "online"},
                    "devices": [{"id": 101, "serial": "USB-SERIAL-001", "status": "online"}],
                },
            )
        if request.url.path == "/api/v1/client-devices/logout":
            return httpx.Response(200, json={"client_id": "desktop-test-1", "offline_count": 1})
        if request.url.path == "/api/v1/devices/999/screenshot":
            return httpx.Response(200, content=b"REMOTE_DEVICE_SHOT", headers={"Content-Type": "image/png"})
        return httpx.Response(200, json={"proxied": request.url.path})

    cfg = GatewayConfig(
        client_id="desktop-test-1",
        machine_name="WIN-QA-01",
        platform="win32",
        server_url="https://atp.example.com",
        local_token="secret-local-token",
        config_path=tmp_path / "config.json",
        outbox_db_path=tmp_path / "outbox.db",
        frontend_dist_dir=dist_dir,
    )
    fake_scrcpy = FakeScrcpyManager()
    app = create_gateway_app(
        cfg,
        remote_transport=httpx.MockTransport(_remote_handler),
        adb_driver=FakeAdbDriver(),
        scrcpy_manager=fake_scrcpy,  # type: ignore[arg-type]
        enable_background_loop=False,
    )

    with TestClient(app, base_url="http://127.0.0.1") as client:
        # 0. DNS rebinding guard rejects non-loopback Host
        evil_resp = client.get("/", headers={"Host": "evil.example.com"})
        assert evil_resp.status_code == 403
        assert evil_resp.json()["detail"] == "forbidden_host_header"

        # 1. Serve SPA
        spa_resp = client.get("/")
        assert spa_resp.status_code == 200
        assert "ATP SPA" in spa_resp.text

        # 2. Unauthorized config update rejected
        bad_cfg = client.put("/api/v1/client/config", json={"server_url": "https://atp.example.com"})
        assert bad_cfg.status_code == 403

        # 3. Reverse proxy login rewrites Set-Cookie cleanly for http://127.0.0.1
        login_resp = client.post("/api/v1/auth/login", json={"username": "alice", "password": "pw"})
        assert login_resp.status_code == 200
        set_cookie = login_resp.headers.get("set-cookie", "")
        assert "Domain=" not in set_cookie
        assert "Secure" not in set_cookie
        assert "SameSite=Lax" in set_cookie

        # 4. Trigger sync-now -> registers device 101 <-> USB-SERIAL-001
        sync_resp = client.post(
            "/api/v1/client/sync-now",
            headers={"X-Local-Token": "secret-local-token"},
        )
        assert sync_resp.status_code == 200
        info = sync_resp.json()
        assert info["is_client"] is True
        assert info["authenticated"] is True
        assert info["local_device_ids"]["101"] == "USB-SERIAL-001"

        remote_calls.clear()

        # 5. Local device mirror / input / UI tree stay 100% local (zero remote HTTP calls!)
        shot_resp = client.get("/api/v1/devices/101/screenshot")
        assert shot_resp.status_code == 200
        assert shot_resp.headers.get("x-atp-transport") == "desktop_usb_local"
        assert shot_resp.content.startswith(b"\x89PNG")

        assert client.post("/api/v1/devices/101/tap", json={"x": 100, "y": 200}).json()["success"] is True
        assert (
            client.post("/api/v1/devices/101/swipe", json={"x1": 10, "y1": 20, "x2": 30, "y2": 40}).json()["success"]
            is True
        )
        assert client.post("/api/v1/devices/101/keyevent", json={"keycode": 3}).json()["success"] is True
        assert client.post("/api/v1/devices/101/text", json={"text": "hello"}).json()["success"] is True
        assert client.get("/api/v1/devices/101/ui-target?x=200&y=1250").json()["target"]["text"] == "立即登录"
        assert client.get("/api/v1/devices/101/ui-anchors").json()["anchors"]["text"] == "立即登录"
        assert len(client.get("/api/v1/devices/101/ui-hierarchy").json()["nodes"]) == 3
        refresh_pkg = client.post("/api/v1/devices/101/packages/refresh")
        assert refresh_pkg.status_code == 202
        assert refresh_pkg.json()["serial"] == "USB-SERIAL-001"
        pkgs = client.get("/api/v1/devices/101/packages").json()
        assert pkgs["packages"] == ["com.demo.app", "com.android.settings"]
        assert pkgs["current_package"] == "com.demo.app"
        assert pkgs["stale"] is False
        step_res = client.post(
            "/api/v1/devices/101/execute-step",
            json={"action": "start_app", "params": {"package": "com.demo.app"}},
        ).json()
        assert step_res["success"] is True
        reconnect_res = client.post("/api/v1/devices/by-id/101/stream/reconnect?force=true").json()
        assert reconnect_res["mode"] == "desktop_usb_local"
        assert remote_calls == []

        # 6. Non-local device (999) falls through to reverse proxy
        remote_shot = client.get("/api/v1/devices/999/screenshot")
        assert remote_shot.status_code == 200
        assert remote_shot.content == b"REMOTE_DEVICE_SHOT"
        assert ("GET", "/api/v1/devices/999/screenshot") in remote_calls

        # 7. Local Scrcpy WS streams metadata + H.264 locally and dispatches touch
        with client.websocket_connect("/ws/scrcpy/devices/101") as ws:
            meta = json.loads(ws.receive_text())
            assert meta["type"] == "metadata"
            assert meta["transport"] == "desktop_usb_local"
            assert meta["serial"] == "USB-SERIAL-001"
            h264 = ws.receive_bytes()
            assert b"sps_fake" in h264
            ws.send_text(json.dumps({"type": "touch", "action": 0, "x": 150, "y": 300}))
            ws.send_text(json.dumps({"type": "key", "keycode": 4}))
            assert fake_scrcpy.touch_event.wait(timeout=2.0)

        assert ("USB-SERIAL-001", 0, 150, 300) in fake_scrcpy.touches

        # 8. Remote non-local device WS returns clear error
        with client.websocket_connect("/ws/scrcpy/devices/999") as ws:
            err = json.loads(ws.receive_text())
            assert err["type"] == "error"
            assert err["code"] == "device_not_local"

        # 9. Clean logout notifies central server
        logout_resp = client.post("/api/v1/client/logout", headers={"X-Local-Token": "secret-local-token"})
        assert logout_resp.status_code == 200
        assert logout_resp.json()["logged_out_remote"] is True


def test_gateway_remote_client_pool_and_trust_env(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    from desktop.gateway.config import GatewayConfig
    from desktop.gateway.sync import DesktopDeviceSyncService

    cfg = GatewayConfig(
        client_id="desktop-pool-test",
        machine_name="POOL-PC",
        platform="win32",
        server_url="http://127.0.0.1:8080",
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
    )
    sync_svc = DesktopDeviceSyncService(cfg, driver=FakeAdbDriver())
    assert sync_svc._trust_env() is False
    monkeypatch.setenv("ATP_DESKTOP_TRUST_ENV", "1")
    assert sync_svc._trust_env() is True
    monkeypatch.delenv("ATP_DESKTOP_TRUST_ENV")

    async def _verify_pool() -> None:
        async with sync_svc.acquire_remote_client() as c1:
            assert c1.trust_env is False
        async with sync_svc.acquire_remote_client() as c2:
            assert c2 is c1  # Persistent Keep-Alive client reused on same loop & server_url
        cfg.server_url = "http://127.0.0.1:9090"
        async with sync_svc.acquire_remote_client() as c3:
            assert c3 is not c1  # Rebuilt when server_url changes
        await sync_svc.close_remote_client()

    asyncio.run(_verify_pool())
    sync_svc.outbox.close()


def test_desktop_gateway_streams_sse_responses_incrementally(tmp_path: Path) -> None:
    import asyncio
    import socket
    import threading
    import uvicorn
    from desktop.gateway.app import create_gateway_app
    from desktop.gateway.config import GatewayConfig

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>ATP SPA</body></html>", encoding="utf-8")

    server_loop_ready = threading.Event()
    server_loop: list[asyncio.AbstractEventLoop] = []
    release_second_chunk = threading.Event()

    class _SseByteStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"token": "part1"}\n\n'
            deadline = asyncio.get_running_loop().time() + 3.0
            while not release_second_chunk.is_set():
                if asyncio.get_running_loop().time() >= deadline:
                    raise TimeoutError("chunk1 was buffered instead of flushed to client")
                await asyncio.sleep(0.01)
            yield b'data: {"token": "part2"}\n\ndata: [DONE]\n\n'

    class _StreamingMockTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-cache"},
                stream=_SseByteStream(),
            )

    cfg = GatewayConfig(
        client_id="desktop-sse-test",
        machine_name="SSE-PC",
        platform="win32",
        server_url="https://atp.example.com",
        local_token="secret-local-token",
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
        frontend_dist_dir=dist_dir,
    )
    app = create_gateway_app(
        cfg,
        remote_transport=_StreamingMockTransport(),
        adb_driver=FakeAdbDriver(),
        scrcpy_manager=FakeScrcpyManager(),  # type: ignore[arg-type]
        enable_background_loop=False,
    )

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))

    def _run_server() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        server_loop.append(loop)
        server_loop_ready.set()
        loop.run_until_complete(server.serve())

    thread = threading.Thread(target=_run_server, daemon=True)
    thread.start()
    assert server_loop_ready.wait(timeout=3.0)

    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5.0) as client:
            for _ in range(50):
                try:
                    if client.get("/api/v1/client/info").status_code == 200:
                        break
                except Exception:
                    import time

                    time.sleep(0.02)

            with client.stream(
                "POST",
                "/api/v1/ai/chat/stream",
                json={"query": "hello"},
                headers={"X-Requested-With": "XMLHttpRequest"},
            ) as resp:
                assert resp.status_code == 200
                it = resp.iter_bytes()
                chunk1 = next(it)
                assert b"part1" in chunk1
                # Proof of non-buffering: chunk1 arrives BEFORE chunk2 is allowed to be produced
                release_second_chunk.set()
                rest = b"".join(it)
                assert b"part2" in rest
                assert b"[DONE]" in rest
    finally:
        server.should_exit = True
        thread.join(timeout=3.0)


def test_desktop_gateway_local_web_recorder_and_server_fallback(tmp_path: Path, monkeypatch) -> None:
    import sys
    from atp_device_engine import LocalWebRecorderManager
    from desktop.gateway.app import create_gateway_app
    from desktop.gateway.config import GatewayConfig

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>ATP SPA</body></html>", encoding="utf-8")

    browsers_root = tmp_path / "playwright-browsers"
    if sys.platform.startswith("win"):
        exe = browsers_root / "chromium-1228" / "chrome-win64" / "chrome.exe"
    elif sys.platform == "darwin":
        exe = (
            browsers_root
            / "chromium-1228"
            / "chrome-mac-arm64"
            / "Google Chrome for Testing.app"
            / "Contents"
            / "MacOS"
            / "Google Chrome for Testing"
        )
    else:
        exe = browsers_root / "chromium-1228" / "chrome-linux64" / "chrome"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"FAKE_CHROMIUM")
    monkeypatch.setattr(
        "atp_device_engine.web_runner.importlib.util.find_spec",
        lambda name: object() if name == "playwright" else None,
    )

    class _FakeAsyncMouse:
        def __init__(self) -> None:
            self.actions: list[tuple[Any, ...]] = []

        async def click(self, x: float, y: float, **_kw: Any) -> None:
            self.actions.append(("click", x, y))

        async def wheel(self, dx: float, dy: float) -> None:
            self.actions.append(("scroll", dx, dy))

    class _FakeAsyncKeyboard:
        async def type(self, _text: str) -> None:
            return None

        async def press(self, _key: str) -> None:
            return None

    class _FakeAsyncPage:
        def __init__(self) -> None:
            self.url = "http://localhost:5173/login"
            self.mouse = _FakeAsyncMouse()
            self.keyboard = _FakeAsyncKeyboard()
            self.main_frame = object()
            self.frames: list[Any] = []

        async def goto(self, url: str, **_kw: Any) -> None:
            if url.endswith("/unavailable"):
                raise RuntimeError("target unavailable")
            self.url = url

        async def reload(self, **_kw: Any) -> None:
            return None

        async def screenshot(self, **_kw: Any) -> bytes:
            return b"\x89PNG\r\n\x1a\nLOCAL_REC"

        async def expose_binding(self, _name: str, _cb: Any) -> None:
            return None

        async def add_init_script(self, _script: str) -> None:
            return None

        async def evaluate(self, script: str) -> Any:
            if "anchorSelector" in script:
                return {"url": self.url, "anchorSelector": "#app", "anchorText": ""}
            return {"title": "本地待测站", "summary": "登录首页"}

        def on(self, _event: str, _cb: Any) -> None:
            return None

        def is_closed(self) -> bool:
            return False

    class _FakeAsyncContext:
        def __init__(self) -> None:
            self.page = _FakeAsyncPage()

        async def new_page(self) -> _FakeAsyncPage:
            return self.page

        async def close(self) -> None:
            return None

    class _FakeAsyncBrowser:
        async def new_context(self, **_kw: Any) -> _FakeAsyncContext:
            return _FakeAsyncContext()

        async def close(self) -> None:
            return None

    launch_calls: list[dict[str, Any]] = []

    class _FakeAsyncChromium:
        async def launch(self, **kw: Any) -> _FakeAsyncBrowser:
            launch_calls.append(dict(kw))
            return _FakeAsyncBrowser()

    class _FakeAsyncPW:
        chromium = _FakeAsyncChromium()

        async def start(self) -> _FakeAsyncPW:
            return self

        async def stop(self) -> None:
            return None

    remote_calls: list[tuple[str, str, str | None]] = []

    def _remote_handler(request: httpx.Request) -> httpx.Response:
        remote_calls.append((request.method, request.url.path, request.headers.get("x-atp-web-recorder-target")))
        if request.url.path == "/api/v1/web-recordings/workers":
            return httpx.Response(
                200,
                json={
                    "mode": "worker",
                    "ready": True,
                    "workers": [
                        {"worker_id": "web-recorder-pod-1", "active_sessions": 0, "capacity": 2, "available": True}
                    ],
                    "registered_count": 1,
                    "available_count": 1,
                },
            )
        if request.url.path == "/api/v1/web-recordings":
            return httpx.Response(
                200,
                json={"id": "srv-rec-1", "status": "recording", "start_url": "https://example.com", "steps": []},
            )
        if request.url.path == "/api/v1/web-recordings/import-local":
            payload = json.loads(request.read().decode("utf-8"))
            return httpx.Response(
                200,
                json={**payload, "asset_ids": [301], "recording_record_id": 88, "assets_persisted": True},
            )
        return httpx.Response(200, json={"proxied": request.url.path})

    cfg = GatewayConfig(
        client_id="desktop-web-rec-1",
        machine_name="WIN-REC-01",
        platform="win32",
        server_url="https://atp.example.com",
        local_token="secret-local-token",
        playwright_browsers_path=str(browsers_root),
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
        frontend_dist_dir=dist_dir,
    )
    rec_mgr = LocalWebRecorderManager(browsers_path=browsers_root, playwright_factory=_FakeAsyncPW)
    app = create_gateway_app(
        cfg,
        remote_transport=httpx.MockTransport(_remote_handler),
        adb_driver=FakeAdbDriver(),
        scrcpy_manager=FakeScrcpyManager(),  # type: ignore[arg-type]
        web_recorder_manager=rec_mgr,
        enable_background_loop=False,
    )

    with TestClient(app, base_url="http://127.0.0.1") as client:
        workers = client.get("/api/v1/web-recordings/workers")
        assert workers.status_code == 200
        wdata = workers.json()
        assert wdata["mode"] == "desktop_local"
        assert wdata["ready"] is True
        assert wdata["local_available"] is True
        assert wdata["workers"][0]["worker_id"] == "desktop-web-rec-1"
        assert wdata["workers"][0]["is_local"] is True
        assert wdata["workers"][1]["worker_id"] == "web-recorder-pod-1"

        remote_calls.clear()
        failed = client.post(
            "/api/v1/web-recordings",
            json={"start_url": "http://localhost:5173/unavailable", "project_id": 1, "browser": "chromium"},
        )
        assert failed.status_code == 400
        assert "target unavailable" in failed.json()["detail"]
        assert rec_mgr.active_count() == 0
        assert remote_calls == []

        trial = client.post(
            "/api/v1/web-recordings",
            json={"start_url": "http://localhost:5173/login", "project_id": 1, "trial_only": True},
        )
        assert trial.status_code == 200
        assert trial.json()["steps"] == []
        trial_id = trial.json()["id"]
        assert rec_mgr.get(trial_id).trial_only
        assert client.post(f"/api/v1/web-recordings/{trial_id}/stop").status_code == 200
        assert client.delete(f"/api/v1/web-recordings/{trial_id}").status_code == 204
        assert client.delete(f"/api/v1/web-recordings/{trial_id}").status_code == 404
        assert client.delete("/api/v1/web-recordings/local-missing").status_code == 404
        assert remote_calls == []
        assert rec_mgr.active_count() == 0

        incomplete = client.post(
            "/api/v1/web-recordings",
            json={
                "start_url": "http://localhost:5173/login",
                "project_id": 1,
                "replay_steps": [{"action": "unknown", "params": {}}],
            },
        )
        assert incomplete.status_code == 400
        assert "续录第 1 步" in incomplete.json()["detail"]
        assert rec_mgr.active_count() == 0
        assert remote_calls == []

        started = client.post(
            "/api/v1/web-recordings",
            json={"start_url": "http://localhost:5173/login", "project_id": 1, "browser": "chromium"},
        )
        assert started.status_code == 200
        sdata = started.json()
        sid = sdata["id"]
        assert sid.startswith("local-")
        assert sdata["recorder_mode"] == "desktop_local"
        assert sdata["headless"] is False
        assert launch_calls and launch_calls[-1]["headless"] is False
        assert remote_calls == []  # Started locally with zero server calls!

        shot = client.post(f"/api/v1/web-recordings/{sid}/screenshot")
        assert shot.status_code == 200
        assert shot.content.startswith(b"\x89PNG")
        assert remote_calls == []

        inter = client.post(
            f"/api/v1/web-recordings/{sid}/interact", json={"action": "click", "params": {"x": 10, "y": 20}}
        )
        assert inter.status_code == 200
        assert inter.json()["ok"] is True

        stopped = client.post(f"/api/v1/web-recordings/{sid}/stop")
        assert stopped.status_code == 200
        st = stopped.json()
        assert st["status"] == "stopped"
        assert st["recording_record_id"] == 88
        assert st["asset_ids"] == [301]
        assert any(path == "/api/v1/web-recordings/import-local" for _, path, _ in remote_calls)

        # Fallback: Firefox automatically falls back to remote server pod
        remote_calls.clear()
        fb = client.post(
            "/api/v1/web-recordings",
            json={"start_url": "https://example.com", "project_id": 1, "browser": "firefox"},
        )
        assert fb.status_code == 200
        assert fb.json()["id"] == "srv-rec-1"
        assert ("POST", "/api/v1/web-recordings", None) in remote_calls

        # Explicit server switch via header forwards to server pod
        remote_calls.clear()
        srv = client.post(
            "/api/v1/web-recordings",
            json={"start_url": "https://example.com", "project_id": 1, "browser": "chromium"},
            headers={"X-ATP-Web-Recorder-Target": "server"},
        )
        assert srv.status_code == 200
        assert srv.json()["id"] == "srv-rec-1"
        assert ("POST", "/api/v1/web-recordings", "server") in remote_calls


def test_desktop_dispatcher_rejects_empty_serial_or_empty_steps(tmp_path):
    from desktop.gateway.config import GatewayConfig
    from desktop.gateway.dispatcher import DesktopDispatchWorker
    from desktop.gateway.sync import DesktopDeviceSyncService

    captured: list[tuple[str, dict]] = []

    def _remote_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/finish"):
            captured.append((request.url.path, json.loads(request.read().decode("utf-8"))))
            return httpx.Response(200, json={"ok": True})
        if request.url.path.endswith("/progress"):
            return httpx.Response(200, json={"cancel_requested": False})
        return httpx.Response(200, json={})

    cfg = GatewayConfig(
        client_id="desktop-dispatch-guard",
        machine_name="WIN-GUARD",
        platform="win32",
        server_url="https://atp.example.com",
        local_token="tok",
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
    )
    sync_svc = DesktopDeviceSyncService(
        cfg, driver=FakeAdbDriver(), remote_transport=httpx.MockTransport(_remote_handler)
    )
    sync_svc._session_cookies = {"atp_access_token": "jwt"}
    worker = DesktopDispatchWorker(sync_svc, progress_interval_sec=5.0)
    try:
        res_no_serial = worker._execute_claimed_job_sync(
            {
                "id": 31,
                "job_type": "case_run",
                "lease_token": "lt-31",
                "project_id": 1,
                "target_run_id": 901,
                "device_serial": "",
                "payload": {"config": {"steps": [{"action": "wait", "params": {"ms": 10}}]}},
            }
        )
        assert res_no_serial["status"] == "failed"

        res_no_steps = worker._execute_claimed_job_sync(
            {
                "id": 32,
                "job_type": "case_run",
                "lease_token": "lt-32",
                "project_id": 1,
                "target_run_id": 902,
                "device_serial": "DEV-01",
                "payload": {"config": {"script_path": "tests/foo.py"}},
            }
        )
        assert res_no_steps["status"] == "failed"
    finally:
        worker.close()

    assert len(captured) == 2
    assert captured[0][1]["status"] == "failed"
    assert "设备序列号" in captured[0][1]["error_message"]
    assert captured[1][1]["status"] == "failed"
    assert "低代码步骤" in captured[1][1]["error_message"]


def test_lowcode_runner_and_locator_assertions_wait_until_retry_and_last_cancel():
    from atp_device_engine.lowcode_runner import execute_lowcode_case
    from atp_device_engine.sink import ExecutionSink

    xml_page = (
        "<hierarchy>"
        '<node index="0" text="其他项" resource-id="com.app:id/item" class="android.widget.TextView" bounds="[0,0][100,100]" visible-to-user="true" />'
        '<node index="1" text="目标项" resource-id="com.app:id/item" class="android.widget.TextView" bounds="[100,200][300,400]" visible-to-user="true" />'
        '<node index="2" text="隐藏文本" resource-id="com.app:id/hidden" class="android.widget.TextView" bounds="[0,0][50,50]" visible-to-user="false" />'
        "</hierarchy>"
    )
    commands: list[tuple[str, ...]] = []

    class _MockDriver:
        def run(self, *args: str, timeout: int = 10) -> str | None:
            commands.append(args)
            if "uiautomator" in args and "dump" in args:
                return "UI hierchary dumped to: /sdcard/window_dump.xml"
            if "cat" in args:
                return xml_page
            if "wm" in args and "size" in args:
                return "Physical size: 1080x2400"
            return ""

    class _CollectSink(ExecutionSink):
        def __init__(self) -> None:
            self.steps = []
            self.summary = None

        def on_step(self, run_id: int, event) -> None:
            self.steps.append(event)

        def on_finish(self, run_id: int, summary) -> None:
            self.summary = summary

    sink = _CollectSink()
    summary = execute_lowcode_case(
        _MockDriver(),  # type: ignore[arg-type]
        serial="DEV-1",
        run_id=501,
        steps=[
            {
                "action": "click",
                "name": "精确点击目标项",
                "params": {"resourceId": "com.app:id/item", "text": "目标项"},
            },
            {
                "action": "swipe",
                "name": "跨分辨率缩放滑动",
                "params": {"x1": 270, "y1": 600, "x2": 270, "y2": 300, "screenWidth": 540, "screenHeight": 1200},
            },
            {"action": "assert_text", "name": "可见文本存在", "params": {"text": "目标项"}},
            {
                "action": "assert_element",
                "name": "可见数量检查",
                "params": {"resourceId": "com.app:id/item", "count": 2},
            },
            {
                "action": "assert_element",
                "name": "隐藏节点不应命中",
                "params": {"resourceId": "com.app:id/hidden", "expect": "absent"},
            },
            {
                "action": "wait_until",
                "name": "等待目标出现",
                "params": {"text": "目标项", "condition": "visible", "timeout_ms": 500, "interval_ms": 100},
            },
        ],
        sink=sink,
    )
    assert summary.status == "passed"
    assert ("-s", "DEV-1", "shell", "input", "tap", "200", "300") in commands
    assert ("-s", "DEV-1", "shell", "input", "swipe", "540", "1200", "540", "600", "300") in commands

    # 隐藏文本在 XML 文本节点中可见性为 false，assert_text 不应误判通过
    sink_hidden = _CollectSink()
    res_hidden = execute_lowcode_case(
        _MockDriver(),  # type: ignore[arg-type]
        serial="DEV-1",
        run_id=502,
        steps=[{"action": "assert_text", "name": "隐藏文本失败", "params": {"text": "隐藏文本"}}],
        sink=sink_hidden,
    )
    assert res_hidden.status == "failed"

    # retry_count 重试并在最后一步取消时上报 skipped
    attempts = {"n": 0}

    def _flaky_or_cancel(serial: str, action: str, params: dict) -> dict:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return {"success": False, "error": "transient"}
        return {"success": True}

    cancel_flag = {"step": 0}
    sink_retry = _CollectSink()

    def _cancel_on_second() -> bool:
        return cancel_flag["step"] >= 1

    original_on_step = sink_retry.on_step

    def _track_step(run_id: int, event) -> None:
        original_on_step(run_id, event)
        cancel_flag["step"] += 1

    sink_retry.on_step = _track_step  # type: ignore[method-assign]
    res_retry = execute_lowcode_case(
        _MockDriver(),  # type: ignore[arg-type]
        serial="DEV-1",
        run_id=503,
        steps=[
            {"action": "click", "name": "重试步骤", "retry_count": 1, "params": {"x": 1, "y": 1}},
            {"action": "wait", "name": "末步被取消", "params": {"ms": 100}},
        ],
        sink=sink_retry,
        cancel_check=_cancel_on_second,
        custom_step_executor=_flaky_or_cancel,
    )
    assert attempts["n"] == 2
    assert res_retry.status == "cancelled"
    assert [s.status for s in sink_retry.steps] == ["passed", "skipped"]


def test_desktop_gateway_web_recorder_loads_and_saves_storage_state(tmp_path):
    from atp_device_engine.web_recorder import LocalWebRecorderManager
    from desktop.gateway.app import create_gateway_app
    from desktop.gateway.config import GatewayConfig

    browsers_root = tmp_path / "pw-browsers"
    chrome_dir = browsers_root / "chromium-1228" / "chrome-win64"
    chrome_dir.mkdir(parents=True)
    (chrome_dir / "chrome.exe").write_bytes(b"MZ")
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html></html>", encoding="utf-8")

    seen_context_kwargs: list[dict] = []
    imported_payloads: list[dict] = []

    class _FakePage:
        url = "https://app.example.com/home"

        def on(self, *_args, **_kwargs):
            pass

        def is_closed(self):
            return False

        async def goto(self, _url: str, **_kwargs):
            return None

        async def evaluate(self, _script: str):
            return {"title": "Home", "summary": "Welcome"}

        async def close(self):
            return None

    class _FakeContext:
        pages = []

        async def expose_binding(self, *_args, **_kwargs):
            pass

        async def add_init_script(self, *_args, **_kwargs):
            pass

        async def new_page(self):
            p = _FakePage()
            self.pages = [p]
            return p

        def on(self, *_args, **_kwargs):
            pass

        async def storage_state(self):
            return {"cookies": [{"name": "new_sid", "value": "val-99"}], "origins": []}

        async def close(self):
            return None

    class _FakeBrowser:
        def on(self, *_args, **_kwargs):
            pass

        async def new_context(self, **kwargs):
            seen_context_kwargs.append(kwargs)
            return _FakeContext()

        async def close(self):
            return None

    class _FakeAsyncPW:
        async def start(self):
            class _PW:
                class _Chromium:
                    async def launch(self, **_kwargs):
                        return _FakeBrowser()

                chromium = _Chromium()

                async def stop(self):
                    return None

            return _PW()

    def _remote_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/projects/1/web-storage-states/admin/content":
            return httpx.Response(
                200,
                json={
                    "name": "admin",
                    "storage_state": {"cookies": [{"name": "old_sid", "value": "1"}], "origins": []},
                },
            )
        if request.url.path == "/api/v1/web-recordings/import-local":
            payload = json.loads(request.read().decode("utf-8"))
            imported_payloads.append(payload)
            return httpx.Response(
                200,
                json={
                    **payload,
                    "recording_record_id": 99,
                    "assets_persisted": True,
                    "saved_storage_state": "next_admin",
                },
            )
        return httpx.Response(200, json={})

    cfg = GatewayConfig(
        client_id="desktop-rec-state-1",
        machine_name="WIN-REC-STATE",
        platform="win32",
        server_url="https://atp.example.com",
        local_token="tok",
        playwright_browsers_path=str(browsers_root),
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
        frontend_dist_dir=dist_dir,
    )
    mgr = LocalWebRecorderManager(browsers_path=browsers_root, playwright_factory=_FakeAsyncPW)
    app = create_gateway_app(
        cfg,
        remote_transport=httpx.MockTransport(_remote_handler),
        adb_driver=FakeAdbDriver(),
        scrcpy_manager=FakeScrcpyManager(),  # type: ignore[arg-type]
        web_recorder_manager=mgr,
        enable_background_loop=False,
    )

    with TestClient(app, base_url="http://127.0.0.1") as client:
        started = client.post(
            "/api/v1/web-recordings",
            json={
                "start_url": "https://app.example.com/home",
                "project_id": 1,
                "browser": "chromium",
                "use_storage_state": "admin",
                "save_storage_state": "next_admin",
            },
        )
        assert started.status_code == 200
        sid = started.json()["id"]
        assert seen_context_kwargs[0]["storage_state"]["cookies"][0]["name"] == "old_sid"

        stopped = client.post(f"/api/v1/web-recordings/{sid}/stop")
        assert stopped.status_code == 200
        data = stopped.json()
        assert data["saved_storage_state"] == "next_admin"
        assert imported_payloads[0]["save_storage_state"] == "next_admin"
        assert imported_payloads[0]["captured_storage_state"]["cookies"][0]["name"] == "new_sid"

        # 路径穿越字符在发往远端前即被网关拦截返回 400
        bad_state = client.post(
            "/api/v1/web-recordings",
            json={
                "start_url": "https://app.example.com/home",
                "project_id": 1,
                "browser": "chromium",
                "use_storage_state": "../../users",
            },
        )
        assert bad_state.status_code == 400


def test_desktop_sync_retains_online_device_across_transient_adb_glitch_and_live_stream(tmp_path: Path) -> None:
    import asyncio
    from atp_device_engine.models import DeviceInfo
    from desktop.gateway.config import GatewayConfig
    from desktop.gateway.sync import DesktopDeviceSyncService

    class FlakyAdbDriver:
        def __init__(self) -> None:
            self.adb_binary = "adb"
            self.sequence: list[tuple[bool, list[DeviceInfo]]] = []

        def scan_devices_checked(self) -> tuple[bool, list[DeviceInfo]]:
            return self.sequence.pop(0)

        def scan_devices(self) -> list[DeviceInfo]:
            return self.scan_devices_checked()[1]

    dev = DeviceInfo(serial="b01ac8cb", status="device", model="OPPO R11")
    driver = FlakyAdbDriver()
    active_streams = {"b01ac8cb"}
    registered_batches: list[list[dict]] = []

    def _remote(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v1/client-devices/register":
            payload = json.loads(req.content.decode("utf-8"))
            registered_batches.append(payload.get("devices", []))
            return httpx.Response(200, json={"devices": [{"id": 5719, "serial": "b01ac8cb"}]})
        if req.url.path == "/api/v1/client-devices/heartbeat":
            return httpx.Response(200, json={"online_device_count": 1, "cancel_job_ids": []})
        return httpx.Response(200, json={})

    cfg = GatewayConfig(
        client_id="desktop-glitch-test",
        machine_name="WIN-GLITCH",
        platform="win32",
        server_url="https://atp.example.com",
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
    )
    sync_svc = DesktopDeviceSyncService(
        cfg,
        driver=driver,  # type: ignore[arg-type]
        remote_transport=httpx.MockTransport(_remote),
        active_stream_serials_fn=lambda: set(active_streams),
        offline_debounce_scans=2,
        quick_recheck_delay_sec=0.0,
    )
    sync_svc.capture_request_auth(cookie_header="sid=tok", authorization="Bearer tok")

    async def _run() -> None:
        # 1. Initial discovery registers b01ac8cb online
        driver.sequence = [(True, [dev])]
        await sync_svc.sync_once()
        assert "b01ac8cb" in sync_svc.local_serials
        assert sync_svc.resolve_local_serial(device_id=5719) == "b01ac8cb"
        assert len(registered_batches) == 1

        # 2. Failed ADB command retains device and does NOT register empty offline
        driver.sequence = [(False, [])]
        await sync_svc.sync_once()
        assert "b01ac8cb" in sync_svc.local_serials
        assert len(registered_batches) == 1

        # 3. Active scrcpy stream keeps device online even when ADB briefly drops it
        driver.sequence = [(True, []), (True, [])]
        await sync_svc.sync_once()
        assert "b01ac8cb" in sync_svc.local_serials

        # 4. Live fallback for device_id works even when cache is temporarily cleared
        sync_svc.local_serials.clear()
        driver.sequence = [(True, [dev])]
        assert sync_svc.resolve_local_serial(device_id=5719) == "b01ac8cb"

        # 5. Genuine unplug after stream closes drops only after debounce threshold
        active_streams.clear()
        driver.sequence = [(True, []), (True, [])]
        await sync_svc.sync_once()
        assert "b01ac8cb" in sync_svc.local_serials  # miss #1 debounced
        driver.sequence = [(True, []), (True, [])]
        await sync_svc.sync_once()
        assert "b01ac8cb" not in sync_svc.local_serials  # miss #2 confirmed offline

        await sync_svc.close_remote_client()

    asyncio.run(_run())
    sync_svc.outbox.close()


def test_desktop_gateway_local_image_preview_and_click_step(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from desktop.gateway.app import create_gateway_app
    from desktop.gateway.config import GatewayConfig

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")

    match_requests: list[dict[str, object]] = []
    driver = FakeAdbDriver()
    fake_scrcpy = FakeScrcpyManager()

    def _remote(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v1/client-devices/register":
            return httpx.Response(200, json={"devices": [{"id": 101, "serial": "USB-SERIAL-001"}]})
        if req.url.path == "/api/v1/devices/101/match-image-preview":
            body = json.loads(req.content.decode("utf-8"))
            match_requests.append(body)
            return httpx.Response(
                200,
                json={"status": "matched", "score": 0.96, "point": [320, 640], "bbox": [300, 620, 340, 660]},
            )
        return httpx.Response(200, json={})

    cfg = GatewayConfig(
        client_id="desktop-img-test",
        machine_name="WIN-IMG",
        platform="win32",
        server_url="https://atp.example.com",
        local_token="tok-img",
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
        frontend_dist_dir=dist_dir,
    )
    app = create_gateway_app(
        cfg,
        remote_transport=httpx.MockTransport(_remote),
        adb_driver=driver,  # type: ignore[arg-type]
        scrcpy_manager=fake_scrcpy,  # type: ignore[arg-type]
        enable_background_loop=False,
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        client.headers.update({"Cookie": "atp_session=demo"})
        client.post("/api/v1/client/sync-now", headers={"X-Local-Token": "tok-img"})

        preview_resp = client.post(
            "/api/v1/devices/101/match-image-preview",
            json={"project_id": 1, "image_object_name": "projects/1/tpl.png"},
        )
        assert preview_resp.status_code == 200
        assert preview_resp.json()["status"] == "matched"
        assert str(match_requests[0]["screenshot_base64"]).startswith("data:image/png;base64,")

        step_resp = client.post(
            "/api/v1/devices/101/execute-step",
            json={
                "action": "click_image",
                "project_id": 1,
                "params": {"image_object_name": "projects/1/tpl.png"},
            },
        )
        assert step_resp.status_code == 200
        assert step_resp.json()["success"] is True
        assert ("-s", "USB-SERIAL-001", "shell", "input", "tap", "320", "640") in driver.commands


def test_desktop_dispatcher_converges_unhandled_exception_to_failed(tmp_path: Path, monkeypatch) -> None:
    from desktop.gateway.config import GatewayConfig
    from desktop.gateway.dispatcher import DesktopDispatchWorker
    from desktop.gateway.sync import DesktopDeviceSyncService

    recorded_finishes: list[dict[str, object]] = []

    def _remote(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v1/client-runs":
            return httpx.Response(201, json={"id": 888})
        if req.url.path == "/api/v1/client-runs/888/finish":
            recorded_finishes.append(json.loads(req.content.decode("utf-8")))
            return httpx.Response(200, json={"status": "failed"})
        return httpx.Response(200, json={})

    cfg = GatewayConfig(
        client_id="desktop-exc-test",
        machine_name="WIN-EXC",
        platform="win32",
        server_url="https://atp.example.com",
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
    )
    sync_svc = DesktopDeviceSyncService(
        cfg,
        driver=FakeAdbDriver(),  # type: ignore[arg-type]
        remote_transport=httpx.MockTransport(_remote),
    )
    sync_svc.capture_request_auth(cookie_header="sid=tok", authorization="Bearer tok")
    worker = DesktopDispatchWorker(sync_svc)

    def _boom(*_args, **_kwargs):
        raise RuntimeError("adb_bridge_crashed")

    monkeypatch.setattr("desktop.gateway.dispatcher.execute_lowcode_case", _boom)

    res = worker._execute_claimed_job_sync(
        {
            "id": 42,
            "job_type": "case_run",
            "project_id": 1,
            "device_id": 101,
            "device_serial": "USB-SERIAL-001",
            "lease_token": "lease-abc",
            "payload": {"case_id": 9, "config": {"steps": [{"action": "wait", "params": {"ms": 10}}]}},
        }
    )
    assert res["status"] == "failed"
    assert "adb_bridge_crashed" in str(res.get("error"))
    assert len(recorded_finishes) == 1
    assert recorded_finishes[0]["status"] == "failed"
    worker.close()
    sync_svc.outbox.close()


def test_desktop_gateway_local_wifi_connect_disconnect_and_worker_routing(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from atp_device_engine.models import DeviceInfo
    from desktop.gateway.app import create_gateway_app
    from desktop.gateway.config import GatewayConfig

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")

    class _WifiDriver(FakeAdbDriver):
        def __init__(self) -> None:
            super().__init__()
            self.attached: list[DeviceInfo] = []
            self.connected_targets: list[str] = []
            self.disconnected_targets: list[str] = []

        def scan_devices_checked(self) -> tuple[bool, list[DeviceInfo]]:
            return True, list(self.attached)

        def connect_tcpip(self, host: str, port: int = 5555, *, timeout: int = 10) -> tuple[bool, str]:
            target = f"{host}:{port}"
            self.connected_targets.append(target)
            self.attached.append(DeviceInfo(serial=target, status="device", model="Pixel-WiFi"))
            return True, f"connected to {target}"

        def disconnect_tcpip(self, serial: str, *, timeout: int = 10) -> tuple[bool, str]:
            self.disconnected_targets.append(serial)
            self.attached = [d for d in self.attached if d.serial != serial]
            return True, f"disconnected {serial}"

    driver = _WifiDriver()
    fake_scrcpy = FakeScrcpyManager()
    remote_connect_calls: list[dict[str, object]] = []
    registered_serials_history: list[list[str]] = []

    def _remote(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v1/client-devices/register":
            body = json.loads(req.content.decode("utf-8"))
            devs = body.get("devices") or []
            registered_serials_history.append([str(d.get("serial")) for d in devs])
            return httpx.Response(
                200,
                json={"devices": [{"id": 701 + idx, "serial": d["serial"]} for idx, d in enumerate(devs)]},
            )
        if req.url.path == "/api/v1/devices/connect":
            body = json.loads(req.content.decode("utf-8"))
            remote_connect_calls.append(body)
            return httpx.Response(
                200,
                json={"success": True, "message": "proxied", "serial": f"{body['host']}:{body.get('port', 5555)}"},
            )
        return httpx.Response(200, json={})

    cfg = GatewayConfig(
        client_id="desktop-wifi-1",
        machine_name="WIN-WIFI",
        platform="win32",
        server_url="https://atp.example.com",
        local_token="tok-wifi",
        config_path=tmp_path / "cfg.json",
        outbox_db_path=tmp_path / "wal.db",
        frontend_dist_dir=dist_dir,
    )
    app = create_gateway_app(
        cfg,
        remote_transport=httpx.MockTransport(_remote),
        adb_driver=driver,  # type: ignore[arg-type]
        scrcpy_manager=fake_scrcpy,  # type: ignore[arg-type]
        enable_background_loop=False,
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        # 0. Unauthenticated local connect is rejected with 401
        res_unauth = client.post("/api/v1/devices/connect", json={"host": "172.16.102.247", "port": 5555})
        assert res_unauth.status_code == 401

        client.headers.update({"Cookie": "atp_session=demo"})

        # 1. Local connect (embedded host:port) stays local and registers with server
        res_local = client.post("/api/v1/devices/connect", json={"host": "172.16.102.247:5555", "port": 5555})
        assert res_local.status_code == 200
        assert res_local.json()["serial"] == "172.16.102.247:5555"
        assert res_local.json()["transport"] == "desktop_usb_local"
        assert driver.connected_targets == ["172.16.102.247:5555"]
        assert remote_connect_calls == []
        assert ["172.16.102.247:5555"] in registered_serials_history

        # 2. Explicit remote Celery worker_id is forwarded to central server
        res_remote = client.post(
            "/api/v1/devices/connect",
            json={"host": "10.0.0.9", "port": 5555, "worker_id": "win-worker-1"},
        )
        assert res_remote.status_code == 200
        assert len(remote_connect_calls) == 1
        assert remote_connect_calls[0]["worker_id"] == "win-worker-1"

        # 3. Other desktop client target returns clear 409
        res_other = client.post(
            "/api/v1/devices/connect",
            json={"host": "172.16.102.248", "port": 5555, "worker_id": "client:other-desktop"},
        )
        assert res_other.status_code == 409
        assert "client_device_local_only" in res_other.json()["detail"]

        # 3b. Busy active job blocks disconnecting that device with 409
        app.state.dispatch_worker.active_job_id = 99
        app.state.dispatch_worker.active_device_serial = "172.16.102.247:5555"
        res_busy = client.post(
            "/api/v1/devices/disconnect",
            json={"serial": "172.16.102.247:5555", "worker_id": "client:desktop-wifi-1"},
        )
        assert res_busy.status_code == 409
        app.state.dispatch_worker.active_job_id = None
        app.state.dispatch_worker.active_device_serial = None

        # 4. Local WiFi device disconnect executes locally and immediately syncs offline
        res_disc = client.post(
            "/api/v1/devices/disconnect",
            json={"serial": "172.16.102.247:5555", "worker_id": "client:desktop-wifi-1"},
        )
        assert res_disc.status_code == 200
        assert res_disc.json()["transport"] == "desktop_usb_local"
        assert driver.disconnected_targets == ["172.16.102.247:5555"]
        assert registered_serials_history[-1] == []

        # 5. Purging offline devices automatically disconnects stale local offline WiFi ADB entries
        driver.attached.append(DeviceInfo(serial="172.16.102.249:5555", status="offline", model="StaleWiFi"))
        app.state.sync_service.local_devices = list(driver.attached)
        res_purge = client.delete("/api/v1/devices/offline/purge")
        assert res_purge.status_code == 200
        assert "172.16.102.249:5555" in driver.disconnected_targets
