from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.services.ios_step_autofill import autofill_android_steps_to_ios
from atp_device_engine import InMemorySink, IosWdaClient, execute_ios_lowcode_case
from atp_device_engine.lowcode_runner import execute_lowcode_case
from desktop.gateway import GatewayConfig, create_gateway_app


def test_wda_frame_requires_local_device_and_only_exports_unique_control_names(tmp_path, monkeypatch):
    xml = """<AppiumAUT><XCUIElementTypeApplication width="390" height="844">
        <XCUIElementTypeButton name="Submit" x="15" y="20" width="40" height="30"/>
        <XCUIElementTypeButton name="Duplicate" x="0" y="20" width="40" height="30"/>
        <XCUIElementTypeButton name="Duplicate" x="10" y="20" width="40" height="30"/>
        <XCUIElementTypeTextField value="private" name="field" x="15" y="30" width="40" height="30"/>
    </XCUIElementTypeApplication></AppiumAUT>"""
    monkeypatch.setattr(IosWdaClient, "screenshot", lambda self: b"png")
    monkeypatch.setattr(IosWdaClient, "source", lambda self: xml)
    config = GatewayConfig("desktop", "QA", "win32", outbox_db_path=tmp_path / "gateway.db")
    app = create_gateway_app(config, enable_background_loop=False)
    with TestClient(app, base_url="http://127.0.0.1", headers={"X-Local-Token": config.local_token}) as client:
        endpoint = "/api/v1/ios-devices/phone/recording-frame"
        assert client.get(endpoint).status_code == 404
        app.state.sync_service.local_ios_udids = {"phone", "other"}
        assert client.get(endpoint).status_code == 409
        app.state.sync_service.ios_wda_ports["other"] = 8101
        response = client.get(endpoint)
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {
            "width": 390,
            "height": 844,
            "png": "cG5n",
            "controls": [{"x": 15, "y": 20, "width": 40, "height": 30, "name": "Submit"}],
        }


def test_ios_autofill_keeps_platform_choices_and_recorded_locators():
    manual = {"strategy": "accessibility_id", "value": "Checkout"}
    source = [
        {"action": "click", "params": {"text": "支付"}, "platform_overrides": {"ios": manual}, "retry_count": 2},
        {"action": "click", "execute_on": ["android"], "params": {"text": "仅安卓"}},
        {"action": "wait", "disabled": True},
    ]
    result = autofill_android_steps_to_ios(source)
    assert result["summary"]["excluded_count"] == 2
    assert result["summary"]["ready_count"] == 1
    assert result["ios_steps"][0]["params"]["value"] == "Checkout"
    assert result["ios_steps"][0]["retry_count"] == 2
    assert result["cross_platform_steps"][0]["platform_overrides"]["ios"] == manual


def test_desktop_replays_same_case_with_per_platform_overrides():
    steps = [
        {"action": "click", "params": {"x": 0, "y": 4}, "platform_overrides": {"ios": {"_action": "tap", "x": 31}}},
        {
            "action": "swipe",
            "execute_on": ["ios"],
            "params": {"x": 0, "y": 8, "to_x": 12, "to_y": 44, "duration_ms": 600},
        },
        {"action": "click", "execute_on": ["ios"], "params": {"strategy": "accessibility_id", "value": "Buy"}},
        {"action": "click", "disabled": True},
        {"action": "wait", "execute_on": ["android"], "params": {"ms": 100}},
    ]
    ios = Mock(spec=IosWdaClient)
    ios.find_element.return_value = "el-id"
    sink = InMemorySink()
    execute_ios_lowcode_case(ios, udid="device", run_id=1, steps=steps, sink=sink)
    ios.tap.assert_called_once_with(31, 4)
    ios.swipe.assert_called_once_with(0, 8, 12, 44, duration_ms=600)
    ios.click_element.assert_called_once_with("el-id")
    assert [event.status for _, event in sink.steps] == ["passed", "passed", "passed", "skipped", "skipped"]
    sink = InMemorySink()
    execute = Mock(return_value={"success": True})
    execute_lowcode_case(Mock(), serial="usb", run_id=2, steps=steps, sink=sink, custom_step_executor=execute)
    assert [event.status for _, event in sink.steps] == ["passed", "skipped", "skipped", "skipped", "passed"]
    assert execute.call_args_list[0].args == ("usb", "click", {"x": 0, "y": 4})
