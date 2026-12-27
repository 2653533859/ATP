"""主定位、备用定位、桌面和续录均走同一组语义定位 API。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from atp_device_engine import web_recorder, web_runner
from app.api.v1.web_recordings import WebRecordingSession
from app.services.web_element_resolution import bind_web_element, locator_to_selector
from app.worker.executors import web_lowcode_executor as worker

VALUE = """用户 "A" 的 '编号' >> \\测试"""


def _asset_params(strategy):
    return bind_web_element(
        {"element_asset_id": 3, "selector": "#retired", "value": "42"},
        SimpleNamespace(
            locator={"strategy": strategy, "value": VALUE},
            fallback_locators=[{"strategy": "placeholder", "value": "备用"}],
            version=2,
        ),
    )


@pytest.mark.parametrize("strategy", ["label", "placeholder"])
@pytest.mark.asyncio
async def test_semantic_locators_keep_literal_text_and_use_native_apis(strategy):
    params = _asset_params(strategy)
    assert not locator_to_selector({"strategy": strategy, "value": VALUE}).startswith(f"{strategy}=")
    for local in (True, False):
        page = Mock()
        native = getattr(page, f"get_by_{strategy}")
        fill = Mock() if local else AsyncMock()
        native.return_value.fill = fill
        if local:
            result = web_runner._execute_step_with_fallbacks(
                page, action="fill", params=params, timeout_ms=100, cancel_check=None
            )
        else:
            result = await worker._execute_step_with_asset_fallback(page, "fill", params, 100)
        assert result["success"]
        native.assert_called_once_with(VALUE, exact=True)
        fill.assert_called_once_with("42", timeout=100)
        page.fill.assert_not_called()


@pytest.mark.asyncio
async def test_fallback_must_switch_native_strategy_and_keep_order():
    params = _asset_params("label")
    for local in (True, False):
        page = Mock()
        stub = Mock if local else AsyncMock
        page.get_by_label.return_value.fill = stub(side_effect=RuntimeError("not found"))
        page.get_by_placeholder.return_value.fill = stub()
        if local:
            result = web_runner._execute_step_with_fallbacks(
                page, action="fill", params=params, timeout_ms=100, cancel_check=None
            )
        else:
            result = await worker._execute_step_with_asset_fallback(page, "fill", params, 100)
        assert result["success"] and result["data"]["fallback_locator_index"] == 1
        page.get_by_placeholder.assert_called_once_with("备用", exact=True)
        page.get_by_placeholder.return_value.fill.assert_called_once_with("42", timeout=100)


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["label", "placeholder"])
async def test_trial_and_recording_can_play_legacy_semantic_selector(strategy):
    for session in (WebRecordingSession, web_recorder.LocalWebRecordingSession):
        page = Mock()
        locator = getattr(page, f"get_by_{strategy}").return_value
        locator.fill = AsyncMock()
        await session._replay_single_step(
            SimpleNamespace(page=page, _page=page), "fill", {"selector": f"{strategy}={VALUE}", "value": "input"}
        )
        locator.fill.assert_awaited_once()
        page.fill.assert_not_called()


def test_desktop_stops_before_fallback_if_cancelled_after_primary():
    params = _asset_params("label")
    page = Mock()
    primary = page.get_by_label.return_value.fill
    primary.side_effect = RuntimeError("not found")
    with pytest.raises(web_runner.WebRunCancelledError):
        web_runner._execute_step_with_fallbacks(
            page, action="fill", params=params, timeout_ms=100, cancel_check=lambda: primary.called
        )
    page.get_by_placeholder.assert_not_called()


@pytest.mark.asyncio
async def test_worker_binds_asset_before_rendering_label_with_numeric_dataset_variable():
    asset = SimpleNamespace(
        project_id=1,
        locator={"strategy": "label", "value": "账户 {{id}}"},
        fallback_locators=[{"strategy": "placeholder", "value": "备用 {{id}}"}],
    )
    db = SimpleNamespace(get=AsyncMock(side_effect=[asset, SimpleNamespace(project_id=1)]))
    case = SimpleNamespace(module_id=1)
    params, _, error = await worker._prepare_web_params(
        db,
        case,
        {"element_asset_id": "{{asset_id}}", "value": "{{name}}"},
        {"asset_id": 12, "name": "{{other}}", "other": "unexpected", "id": 42},
    )
    assert not error
    assert [locator["value"] for locator in params["_asset_locators"]] == ["账户 42", "备用 42"]
    assert params["value"] == "{{other}}" and params["element_asset_id"] == "12"
    assert asset.locator["value"] == "账户 {{id}}"
