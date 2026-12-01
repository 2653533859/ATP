"""Standalone Phase 5 tests for desktop iOS USB WDA engine and installer packaging contracts."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from typing import Any

from atp_device_engine import (
    InMemorySink,
    IosWdaClient,
    build_wda_forward_command,
    discover_ios_devices,
    execute_ios_lowcode_case,
)
from atp_device_engine.ios_driver import _parse_pymobiledevice3_list, _parse_xctrace_list

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_ios_device_discovery_parsers_and_forward_command(monkeypatch):
    sample_pm3 = json.dumps(
        [
            {
                "Identifier": "00008130-0011223344556677",
                "DeviceName": "iPhone 15 Pro",
                "ProductType": "iPhone16,1",
                "ProductVersion": "17.5",
                "ConnectionType": "USB",
            }
        ]
    )
    pm3_devices = _parse_pymobiledevice3_list(sample_pm3)
    assert len(pm3_devices) == 1
    assert pm3_devices[0].udid == "00008130-0011223344556677"
    assert pm3_devices[0].model == "iPhone16,1"
    assert pm3_devices[0].os_version == "17.5"

    xctrace_out = """== Devices ==
MacBook Pro (00008112-AAAABBBBCCCCDDDD)
iPhone 14 Plus (17.2) (00008110-1234567890ABCDEF)
== Simulators ==
iPhone 15 Simulator (17.2) (AAAA-BBBB)
"""
    xc_devices = _parse_xctrace_list(xctrace_out)
    assert len(xc_devices) == 1
    assert xc_devices[0].udid == "00008110-1234567890ABCDEF"
    assert xc_devices[0].name == "iPhone 14 Plus"

    monkeypatch.setattr("shutil.which", lambda name: f"/usr/local/bin/{name}")
    fwd = build_wda_forward_command("UDID-1", local_port=8101)
    assert fwd == ["/usr/local/bin/pymobiledevice3", "usbmux", "forward", "--serial", "UDID-1", "8101", "8100"]

    class _Proc:
        returncode = 0
        stdout = sample_pm3

    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: _Proc())
    discovered = discover_ios_devices(pymobiledevice3_bin="pymobiledevice3")
    assert len(discovered) == 1 and discovered[0].udid == "00008130-0011223344556677"


def test_ios_wda_client_and_lowcode_runner_over_loopback_http():
    recorded_actions: list[tuple[str, str, Any]] = []
    source_xml = """<AppiumAUT>
      <XCUIElementTypeApplication name="DemoApp" label="DemoApp" x="0" y="0" width="390" height="844" visible="true">
        <XCUIElementTypeButton name="login_btn" label="登录" x="40" y="400" width="200" height="50" visible="true" />
      </XCUIElementTypeApplication>
    </AppiumAUT>"""

    class _WdaHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/status":
                self._send_json({"value": {"ready": True}})
            elif self.path.endswith("/source"):
                self._send_json({"value": source_xml})
            elif self.path.endswith("/screenshot"):
                self._send_json(
                    {
                        "value": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYPgPAAEDAQAIicLsAAAAASUVORK5CYII="
                    }
                )
            else:
                self._send_json({"value": {}})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            recorded_actions.append(("POST", self.path, body))
            if self.path == "/session":
                self._send_json({"value": {"sessionId": "wda-sess-1"}})
            else:
                self._send_json({"value": None})

        def do_DELETE(self) -> None:  # noqa: N802
            recorded_actions.append(("DELETE", self.path, None))
            self._send_json({"value": None})

        def _send_json(self, obj: dict[str, Any]) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), _WdaHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        client = IosWdaClient(f"http://127.0.0.1:{port}", timeout=5.0)
        assert client.status()["value"]["ready"] is True
        sink = InMemorySink()
        screenshots: list[tuple[int, int]] = []
        summary = execute_ios_lowcode_case(
            client,
            udid="IOS-UDID-1",
            run_id=501,
            steps=[
                {"action": "start_app", "name": "启动应用", "params": {"bundleId": "com.example.ios"}},
                {"action": "click", "name": "点击登录", "params": {"name": "login_btn"}},
                {"action": "input", "name": "输入文本", "params": {"text": "alice"}},
                {"action": "assert_text", "name": "断言登录按钮", "params": {"text": "登录"}},
            ],
            sink=sink,
            screenshot_uploader=lambda idx, raw: screenshots.append((idx, len(raw))) or f"/media/ios/{idx}.png",
        )
        assert summary.status == "completed" or summary.status == "passed"
        assert summary.status == "passed"
        assert len(sink.steps) == 4 and len(screenshots) == 4
        assert any(p == "/session/wda-sess-1/wda/apps/launch" for _, p, _ in recorded_actions)
        assert any(p == "/session/wda-sess-1/wda/keys" for _, p, _ in recorded_actions)
        assert ("DELETE", "/session/wda-sess-1", None) in recorded_actions

        # Collaborative cancel marks unexecuted steps skipped
        sink_cancel = InMemorySink()
        cancelled_summary = execute_ios_lowcode_case(
            client,
            udid="IOS-UDID-1",
            run_id=502,
            steps=[
                {"action": "wait", "name": "长等待", "params": {"ms": 5000}},
                {"action": "click", "name": "后续步骤", "params": {"x": 10, "y": 10}},
            ],
            sink=sink_cancel,
            cancel_check=lambda: True,
        )
        assert cancelled_summary.status == "cancelled"
        assert len(sink_cancel.steps) == 2
        assert sink_cancel.steps[0][1].status == "skipped"

        # Invalid/non-finite coords are handled cleanly as failed step instead of crashing
        sink_bad = InMemorySink()
        bad_summary = execute_ios_lowcode_case(
            client,
            udid="IOS-UDID-1",
            run_id=503,
            steps=[{"action": "swipe", "name": "非法滑动", "params": {"x1": "nan", "y1": 0, "x2": 100, "y2": 100}}],
            sink=sink_bad,
        )
        assert bad_summary.status == "failed"
        assert sink_bad.steps[0][1].status == "failed"
    finally:
        server.shutdown()
        server.server_close()


def test_desktop_packaging_contracts_and_resource_staging(tmp_path: Path):
    pkg = json.loads((REPO_ROOT / "desktop" / "package.json").read_text(encoding="utf-8"))
    assert "dist:win:msi" in pkg["scripts"]
    assert "dist:mac" in pkg["scripts"]
    win_targets = {item["target"] for item in pkg["build"]["win"]["target"]}
    mac_targets = {item["target"] for item in pkg["build"]["mac"]["target"]}
    assert {"nsis", "msi"} <= win_targets
    assert "dmg" in mac_targets
    extra_tos = {item["to"] for item in pkg["build"]["extraResources"]}
    assert {"gateway-bin", "bin"} <= extra_tos

    wf_text = (REPO_ROOT / ".github" / "workflows" / "desktop-release.yml").read_text(encoding="utf-8")
    assert "windows-latest" in wf_text and "macos-latest" in wf_text
    assert "build-desktop-gateway.py" in wf_text
    assert "websockets" in wf_text
    assert "dist:mac:arm64" in wf_text and "dist:mac:x64" in wf_text

    gw_build_text = (REPO_ROOT / "scripts" / "build-desktop-gateway.py").read_text(encoding="utf-8")
    assert "websockets" in gw_build_text and "PIL.Image" in gw_build_text

    sh_bytes = (REPO_ROOT / "scripts" / "package-desktop.sh").read_bytes()
    assert b"\r\n" not in sh_bytes

    import importlib.util

    spec = importlib.util.spec_from_file_location("build_dg", REPO_ROOT / "scripts" / "build-desktop-gateway.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    fake_repo = tmp_path / "repo"
    (fake_repo / "backend" / "assets").mkdir(parents=True)
    (fake_repo / "frontend" / "dist").mkdir(parents=True)
    (fake_repo / "backend" / "assets" / "scrcpy-server.jar").write_bytes(b"JAR")
    (fake_repo / "frontend" / "dist" / "index.html").write_text("<h1>ATP</h1>", encoding="utf-8")
    fake_adb = tmp_path / ("adb.exe" if Path(".").anchor else "adb")
    fake_adb.write_bytes(b"ADB")
    fake_pw = tmp_path / "pw-src" / "chromium-1228"
    (fake_pw / "chrome-win64").mkdir(parents=True)
    (fake_pw / "chrome-win64" / "chrome.exe").write_bytes(b"CHROME")

    staged = mod.stage_desktop_resources(
        repo_root=fake_repo,
        adb_path=fake_adb,
        include_frontend_dist=True,
        include_playwright_browsers=True,
        playwright_browsers_path=fake_pw.parent,
    )
    assert "scrcpy_server_jar" in staged
    assert "frontend_dist" in staged
    assert "playwright_chromium" in staged
    assert (fake_repo / "desktop" / "resources" / "scrcpy-server.jar").read_bytes() == b"JAR"
    assert (
        fake_repo / "desktop" / "resources" / "playwright-browsers" / "chromium-1228" / "chrome-win64" / "chrome.exe"
    ).read_bytes() == b"CHROME"
