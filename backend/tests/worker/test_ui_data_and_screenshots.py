"""数据行、参数渲染和截图结果在桌面与 Worker 间保持一致。"""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from atp_device_engine import InMemorySink, ios_runner, lowcode_runner, web_runner
from app.worker.executors import android_lowcode_executor, ios_executor, web_lowcode_executor


@pytest.mark.parametrize(
    "render",
    [
        android_lowcode_executor._replace_vars_in_params,
        web_lowcode_executor._replace_vars_in_params,
        ios_executor._render_params,
        lowcode_runner.replace_vars_in_params,
        web_runner.replace_vars_in_params,
        ios_runner.replace_vars_in_params,
    ],
)
def test_typed_rows_keep_text_and_json_types_without_reinterpreting_values(render):
    fields = {"id": 42, "zero": 0, "ok": False, "optional": None, "arr": ["示例", 2], "literal": "{{id}}"}
    params = {
        "text": "order-{{id}}-{{zero}}/{{ok}}/{{optional}}/{{missing}}/{{literal}}",
        "selector": "{{id}}",
        "nested": {"values": ["{{arr}}", True, 3, {"input": "v={{ id }}"}]},
        "json": {"id": "{{id}}", "items": "{{arr}}", "raw": ["{{ok}}", "{{optional}}"], "label": "id-{{id}}"},
    }
    rendered = render(params, fields)
    assert rendered["text"] == "order-42-0/false//{{missing}}/{{id}}"
    assert rendered["selector"] == "42"
    assert rendered["nested"] == {"values": ['["示例",2]', True, 3, {"input": "v=42"}]}
    assert rendered["json"] == {"id": 42, "items": ["示例", 2], "raw": [False, None], "label": "id-42"}
    assert params["selector"] == "{{id}}"
    rendered["json"]["items"].append("new")
    assert len(fields["arr"]) == 2


def test_desktop_device_dispatch_keeps_input_typed_until_rendered():
    observed = []
    result = lowcode_runner.execute_lowcode_case(
        object(),
        serial="demo",
        run_id=5,
        steps=[{"action": "input", "params": {"text": "{{id}}/{{ok}}", "data": {"value": "{{id}}"}}}],
        extra_vars={"id": 42, "ok": True},
        sink=InMemorySink(),
        custom_step_executor=lambda serial, action, params: observed.append(params) or {"success": True},
    )
    assert result.status == "passed"
    assert observed == [{"text": "42/true", "data": {"value": 42}}]


@pytest.mark.parametrize("os_name", ["android", "ios"])
@pytest.mark.parametrize(
    "mode", ["capture", "empty", "offline", "missing", "whitespace", "retry", "success", "optional"]
)
def test_required_screenshot_never_passes_without_an_uploaded_url(monkeypatch, os_name, mode):
    sink = InMemorySink()
    capture = Mock(return_value=b"" if mode == "empty" else b"PNG")
    if mode == "capture":
        capture.side_effect = OSError("private-capture-error")
    uploads = []

    def upload(index, data):
        uploads.append((index, data))
        if mode in {"offline", "optional"} or (mode == "retry" and len(uploads) == 1):
            raise OSError("private-upload-error")
        return "  " if mode == "whitespace" else "/media/step0.png"

    kwargs = dict(
        run_id=7,
        sink=sink,
        steps=[{"action": "wait", "params": {"ms": 0}} if mode == "optional" else {"action": "screenshot"}],
        screenshot_uploader=None if mode == "missing" else upload,
    )
    if os_name == "android":
        monkeypatch.setattr(lowcode_runner, "capture_screenshot", lambda *a, **kw: (capture(), "png"))
        result = lowcode_runner.execute_lowcode_case(object(), serial="demo", **kwargs)
    else:
        client = SimpleNamespace(screenshot=capture, create_session=lambda **kw: None, delete_session=lambda: None)
        result = ios_runner.execute_ios_lowcode_case(client, udid="demo", **kwargs)
    step = sink.steps[0][1]
    if mode in {"success", "retry"}:
        assert result.status == step.status == "passed"
        assert step.screenshot_url == "/media/step0.png"
        assert uploads == [(0, b"PNG")] * (2 if mode == "retry" else 1)
        assert capture.call_count == 1
    elif mode == "optional":
        assert result.status == step.status == "passed" and step.screenshot_url is None
    else:
        assert result.status == step.status == "failed"
        assert "截图" in step.error_message and "private-" not in step.error_message
        assert not step.screenshot_url
        if mode in {"empty", "capture", "missing"}:
            assert not uploads


@pytest.mark.parametrize(
    ("uploaded", "address"),
    [(None, None), ("", None), ("  ", None), (True, None), ({"error": "no upload"}, None), ("  /a.png  ", "/a.png")],
)
def test_screenshot_address_must_be_non_empty_text(uploaded, address):
    from app.services.step_outcome import screenshot_address
    from atp_device_engine.step_screenshot import screenshot_address as desktop_screenshot_address

    assert screenshot_address(uploaded) == desktop_screenshot_address(uploaded) == address
