"""Use identical screens to verify Android worker, Appium and standalone desktop matching."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.worker.executors import android_lowcode_executor as worker, web_lowcode_executor as web
from app.worker.executors.ios_executor import IosAppiumClient
from atp_device_engine import InMemorySink, ios_runner, lowcode_runner, web_runner

ANDROID = """<hierarchy><node resource-id="demo:id/paid_hint" text="支付中" content-desc="订单 &amp; 信息" class="Text"
package="unused" visible-to-user="true"/>
<node resource-id="demo:id/b" text="其他"/>
<node visible-to-user="false"><node text="支付成功" resource-id="demo:id/paid"/></node>
<node text="支付成功" visible-to-user="false"/></hierarchy>"""

IOS = """<AppiumAUT><XCUIElementTypeButton name="paid_hint" value="支付中" label="订单 &amp; 信息" visible="true" other="unused"/>
<XCUIElementTypeOther visible="false"><XCUIElementTypeButton name="paid" label="支付成功"/></XCUIElementTypeOther>
<XCUIElementTypeStaticText visible="false" label="支付成功"/></AppiumAUT>"""


@pytest.mark.parametrize(
    "action,params,ok",
    [
        ("assert_text", {"text": "支付成功"}, False),
        ("assert_text", {"text": "unused"}, False),
        ("assert_text", {"text": "订单 & 信息"}, True),
        ("assert_text", {"text": "支付", "expect": "absent"}, False),
        ("assert_text", {"text": "支付成功", "expect": "absent"}, True),
        ("assert_element", {"resourceId": "demo:id/paid"}, False),
        ("assert_element", {"resource_id": "demo:id/paid_hint", "text": "其他"}, False),
        (
            "assert_element",
            {"resourceId": "demo:id/paid_hint", "className": "Text", "text": "支付中", "contentDesc": "订单 & 信息"},
            True,
        ),
        ("assert_element", {"text": "支付中", "count": 2}, False),
        ("assert_element", {"resourceId": "demo:id/paid_hint", "expect": "absent"}, False),
        ("assert_element", {"resourceId": "demo:id/paid", "expect": "absent"}, True),
        ("assert_element", {"expect": "absent"}, False),
    ],
)
def test_android_visible_attributes(monkeypatch, action, params, ok):
    dump = "UI dump\n" + ANDROID + "\nend"
    monkeypatch.setattr(worker, "_uiautomator_dump", lambda *a, **k: (True, dump))
    monkeypatch.setattr(lowcode_runner, "dump_ui_hierarchy_xml", lambda *a, **k: (dump, {}))
    assert worker._execute_step_sync("dev", action, params)["success"] is ok
    assert lowcode_runner._execute_adb_step(None, "dev", action, params)["success"] is ok


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action,params,ok",
    [
        ("assert_text", {"text": "支付成功"}, False),
        ("assert_text", {"text": "订单 & 信息"}, True),
        ("assert_text", {"text": "unused"}, False),
        ("assert_text", {"text": "支付中", "expect": "absent"}, False),
        ("assert_element", {"name": "paid"}, False),
        ("assert_element", {"name": "paid", "expect": "absent"}, True),
        ("assert_element", {"name": "paid_hint", "expect": "absent"}, False),
        ("assert_element", {"name": "paid_hint", "label": "别的元素"}, False),
        ("assert_element", {"name": "paid_hint", "label": "订单 & 信息"}, True),
    ],
)
async def test_ios_visible_attributes(action, params, ok):
    desktop = SimpleNamespace(source=lambda: IOS)
    assert ios_runner._execute_ios_step(desktop, action, params)["success"] is ok
    appium = IosAppiumClient("http://example.test", http_client=Mock())
    appium.session_id = "test"
    appium._request = AsyncMock(return_value=IOS)
    assert (await appium.execute_step(action, params))["success"] is ok


@pytest.mark.parametrize("xml", ["", "<hierarchy><broken></hierarchy>", "paid"])
def test_broken_hierarchy_is_not_proof_of_absence(monkeypatch, xml):
    monkeypatch.setattr(worker, "_uiautomator_dump", lambda *a, **k: (True, xml))
    monkeypatch.setattr(lowcode_runner, "dump_ui_hierarchy_xml", lambda *a, **k: (xml, {}))
    negative = {"expect": "absent", "resourceId": "paid"}
    results = [
        worker._execute_step_sync("dev", "assert_element", negative),
        lowcode_runner._execute_adb_step(None, "dev", "assert_element", negative),
        ios_runner._execute_ios_step(SimpleNamespace(source=lambda: xml), "assert_element", negative),
    ]
    assert all(not item["success"] and "XML" in item["error"] for item in results)


@pytest.mark.parametrize("platform", ["android", "ios", "web"])
@pytest.mark.parametrize(
    "steps,status",
    [([], "error"), ([{"action": "click", "disabled": True}, {"action": "click", "execute_on": ["other"]}], "skipped")],
)
def test_no_executable_desktop_steps_cannot_pass(platform, steps, status):
    sink = InMemorySink()
    kwargs = dict(run_id=12, steps=steps, sink=sink)
    if platform == "android":
        result = lowcode_runner.execute_lowcode_case(None, serial="fake", **kwargs)
    elif platform == "ios":
        result = ios_runner.execute_ios_lowcode_case(
            SimpleNamespace(delete_session=lambda: None), udid="fake", **kwargs
        )
    else:
        result = web_runner.execute_web_lowcode_case(
            config={}, playwright_factory=Mock(side_effect=AssertionError("browser launched")), **kwargs
        )
    assert result.status == status
    assert result.error_message and sink.finishes == [(12, result)]
    assert [s.status for _, s in sink.steps] == ["skipped"] * len(steps)
    if steps:
        assert result.summary["executed_steps"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("params", [{}, {"selector": "#ok"}, {"expected_text": "   ", "template_image": "  "}])
async def test_visual_check_needs_an_expectation(params):
    result = await web._execute_step(None, "assert_visual_element", params, 1500)
    assert result["success"] is False
    assert "缺少" in result["error"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "visible,expect,ok",
    [
        ([True], {"expect": "absent"}, False),
        ([], {"expect": "absent"}, True),
        ([False], {"expect": "absent"}, True),
        ([False], {}, False),
        ([True, False], {"count": 2}, False),
        ([True, True], {"count": 2}, True),
        ([True, True], {"min_count": 3}, False),
    ],
)
async def test_native_ios_locator_checks_displayed_count(visible, expect, ok):
    from atp_device_engine.ios_driver import IosWdaClient

    params = {"strategy": "xpath", "value": "//XCUIElementTypeButton", **expect}

    def respond(method, path, body):
        if path.endswith("/elements"):
            assert method == "POST" and body == {"using": "xpath", "value": params["value"]}
            return [{"ELEMENT": str(i)} for i in range(len(visible))]
        if path.endswith("/element"):
            return {"ELEMENT": "0"}
        assert path.endswith("/displayed") and method == "GET"
        return visible[int(path.split("/")[-2])]

    async def remote(method, path, *, json_body=None):
        return respond(method, path, json_body)

    client = IosAppiumClient("http://example.test", http_client=Mock())
    local = IosWdaClient("http://127.0.0.1:8100")
    client.session_id = local.session_id = "s1"
    client._request = remote
    local._request = lambda method, path, body=None: {"value": respond(method, path, body)}
    desktop = ios_runner._execute_ios_step(local, "assert_element", params)
    server = await client.execute_step("assert_element", params)
    assert server["success"] is ok and desktop["success"] is ok
    if ok:
        assert server["data"]["matched_count"] == desktop["data"]["matched_count"] == sum(visible)


@pytest.mark.parametrize(
    "source",
    [
        "<node text='确定' />",
        "<hierarchy><node visible-to-user='false' text='确定' /></hierarchy>",
        "<hierarchy><node resource-id='demo:id/确定'/></hierarchy>",
    ],
)
def test_visual_text_check_requires_a_visible_node_in_a_real_dump(monkeypatch, source):
    monkeypatch.setattr(worker, "_uiautomator_dump", lambda *a, **kw: (True, source))
    result = worker._execute_step_sync("device", "assert_visual_element", {"expected_text": "确定"})
    assert result["success"] is False
