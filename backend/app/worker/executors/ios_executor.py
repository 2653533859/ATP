"""Appium/XCUITest executor for iOS cases.

The worker talks to the standard W3C WebDriver/Appium HTTP protocol directly,
so the web/API process does not need the Appium Python client installed.  A
macOS worker still needs Appium 2, XCUITest and a signed WDA to execute it.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import time
from typing import Any

import httpx
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.minio_client import presigned_url, read_bytes, upload_bytes
from app.services.strict_image_matcher import (
    assert_image_strict,
    locate_image_two_frame_stable,
    validate_visual_template_object_name,
)
from app.services.visual_assertion import parse_image_template_bytes
from app.models.case import RunStatus, StepResult, TestCase, TestRun
from app.models.ios import IosApp, IosDevice
from app.models.project import Module
from app.services.ios_device_leases import (
    IosDeviceLeaseConflict,
    acquire_ios_device_lease,
    heartbeat_ios_device_lease,
    release_ios_device_lease,
)
from app.services.ios_wda_session_healer import is_wda_session_crash, recover_wda_session
from app.services.step_outcome import (
    SKIP_REASON_UPSTREAM_ABORTED,
    build_synthetic_skipped_step,
    evaluate_step_failure_outcome,
    normalize_error_strategy,
)
from app.services.step_retry import execute_ui_step_with_retry, parse_ui_retry_count
from app.services.step_result_collector import StepResultBatchCollector
from functools import partial
from app.worker.executors.events import safe_publish_run_event

logger = logging.getLogger(__name__)


class AppiumProtocolError(RuntimeError):
    pass


class IosAppiumClient:
    """Small async client for the W3C WebDriver subset used by ATP."""

    def __init__(self, server_url: str, *, timeout: float = 30.0, http_client: httpx.AsyncClient | None = None):
        self.server_url = server_url.rstrip("/")
        self.http = http_client or httpx.AsyncClient(timeout=timeout)
        self._owns_client = http_client is None
        self.session_id: str | None = None
        self.capabilities: dict[str, Any] = {}

    async def close(self) -> None:
        if self._owns_client:
            await self.http.aclose()

    async def _request(self, method: str, path: str, *, json_body: dict | None = None) -> Any:
        response = await self.http.request(method, f"{self.server_url}{path}", json=json_body)
        try:
            payload = response.json()
        except ValueError as exc:
            raise AppiumProtocolError(f"Appium 返回了非 JSON 响应: HTTP {response.status_code}") from exc
        if response.status_code >= 400:
            raise AppiumProtocolError(str(payload.get("value") or payload))
        value = payload.get("value", payload)
        if isinstance(value, dict) and value.get("error"):
            raise AppiumProtocolError(str(value))
        return value

    def _session_path(self, suffix: str = "") -> str:
        if not self.session_id:
            raise AppiumProtocolError("Appium 会话尚未建立")
        return f"/session/{self.session_id}{suffix}"

    async def start_session(
        self,
        *,
        udid: str,
        device_name: str | None,
        platform_version: str | None,
        bundle_id: str | None,
        app: str | None,
    ) -> str:
        always_match: dict[str, Any] = {
            "platformName": "iOS",
            "appium:automationName": "XCUITest",
            "appium:udid": udid,
            "appium:noReset": True,
        }
        if device_name:
            always_match["appium:deviceName"] = device_name
        if platform_version:
            always_match["appium:platformVersion"] = platform_version
        if bundle_id:
            always_match["appium:bundleId"] = bundle_id
        if app:
            always_match["appium:app"] = app
        value = await self._request(
            "POST",
            "/session",
            json_body={"capabilities": {"alwaysMatch": always_match, "firstMatch": [{}]}},
        )
        if not isinstance(value, dict):
            raise AppiumProtocolError("Appium 创建会话响应格式无效")
        self.session_id = str(value.get("sessionId") or value.get("session_id") or "")
        if not self.session_id:
            raise AppiumProtocolError("Appium 响应缺少 sessionId")
        self.capabilities = always_match
        return self.session_id

    async def quit(self) -> None:
        if self.session_id:
            try:
                await self._request("DELETE", self._session_path())
            finally:
                self.session_id = None

    @staticmethod
    def _locator(params: dict[str, Any]) -> dict[str, str]:
        strategy = str(params.get("strategy") or "accessibility_id")
        value = params.get("value") or params.get("accessibility_id") or params.get("text")
        if not value:
            raise AppiumProtocolError("iOS 元素定位缺少 value")
        strategies = {
            "accessibility_id": "accessibility id",
            "id": "id",
            "xpath": "xpath",
            "class_name": "class name",
            "predicate": "-ios predicate string",
            "class_chain": "-ios class chain",
        }
        return {"using": strategies.get(strategy, strategy), "value": str(value)}

    async def _assert_locator(self, params: dict[str, Any]) -> dict[str, Any]:
        from app.services.mobile_assertions import assert_visible_count

        locator = self._locator(params)
        elements = await self._request("POST", self._session_path("/elements"), json_body=locator)
        if not isinstance(elements, list):
            raise AppiumProtocolError("Appium 元素列表格式无效")
        visible = []
        for item in elements:
            element = (
                (item.get("element-6066-11e4-a52e-4f735466cecf") or item.get("ELEMENT"))
                if isinstance(item, dict)
                else None
            )
            if not element:
                raise AppiumProtocolError("Appium 元素标识无效")
            displayed = await self._request("GET", self._session_path(f"/element/{element}/displayed"))
            if not isinstance(displayed, bool):
                raise AppiumProtocolError("Appium 可见性响应格式无效")
            if displayed:
                visible.append(element)
        result = assert_visible_count(len(visible), params, locator["value"])
        if visible and result["success"]:
            result["element_id"] = visible[0]
        return result

    async def find_element(self, params: dict[str, Any]) -> str:
        result = await self._request("POST", self._session_path("/element"), json_body=self._locator(params))
        if not isinstance(result, dict):
            raise AppiumProtocolError("Appium 元素响应格式无效")
        return str(result.get("element-6066-11e4-a52e-4f735466cecf") or result.get("ELEMENT") or "")

    async def execute_step(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "assert_element" and (params.get("strategy") or params.get("value")):
            return await self._assert_locator(params)
        if action in {"assert_text", "assert_element"}:
            from app.services.mobile_assertions import assert_mobile_source

            source = await self._request("GET", self._session_path("/source"))
            return assert_mobile_source(source if isinstance(source, str) else "", action, params, android=False)
        if action in {"click", "input"}:
            element = await self.find_element(params)
            if action == "click":
                await self._request("POST", self._session_path(f"/element/{element}/click"), json_body={})
            elif action == "input":
                if params.get("clear", True):
                    await self._request("POST", self._session_path(f"/element/{element}/clear"), json_body={})
                await self._request(
                    "POST",
                    self._session_path(f"/element/{element}/value"),
                    json_body={"text": str(params.get("text", "")), "value": list(str(params.get("text", "")))},
                )
            return {"success": True, "element_id": element}
        if action == "wait":
            raw_sec = params.get("seconds", params.get("timeout"))
            if raw_sec is not None:
                seconds = max(0.0, min(float(raw_sec), 300.0))
            elif params.get("ms") is not None:
                seconds = max(0.0, min(float(params["ms"]) / 1000.0, 300.0))
            else:
                seconds = 1.0
            await asyncio.sleep(seconds)
            return {"success": True, "wait_seconds": seconds}
        if action == "screenshot":
            return {"success": True, "screenshot_base64": await self.screenshot()}
        if action == "back":
            await self._request("POST", self._session_path("/back"), json_body={})
            return {"success": True}
        if action == "home":
            await self._request("POST", self._session_path("/appium/device/press_button"), json_body={"name": "home"})
            return {"success": True}
        if action == "start_app":
            bundle_id = str(params.get("bundle_id") or "")
            await self._request(
                "POST", self._session_path("/appium/device/activate_app"), json_body={"bundleId": bundle_id}
            )
            return {"success": True, "bundle_id": bundle_id}
        if action == "stop_app":
            bundle_id = str(params.get("bundle_id") or "")
            await self._request(
                "POST", self._session_path("/appium/device/terminate_app"), json_body={"bundleId": bundle_id}
            )
            return {"success": True, "bundle_id": bundle_id}
        if action == "get_source":
            return {"success": True, "source": str(await self._request("GET", self._session_path("/source")))[:200_000]}
        if action == "tap":
            await self._request(
                "POST", self._session_path("/actions"), json_body={"actions": [_touch_actions(params, "tap")]}
            )
            return {"success": True}
        if action == "swipe":
            await self._request(
                "POST", self._session_path("/actions"), json_body={"actions": [_touch_actions(params, "swipe")]}
            )
            return {"success": True}
        raise AppiumProtocolError(f"未知 iOS 操作类型: {action}")

    async def screenshot(self) -> str:
        value = await self._request("GET", self._session_path("/screenshot"))
        if not isinstance(value, str):
            raise AppiumProtocolError("Appium 截图响应格式无效")
        return value

    async def window_rect(self) -> dict[str, Any] | None:
        try:
            value = await self._request("GET", self._session_path("/window/rect"))
            return value if isinstance(value, dict) else None
        except Exception:
            return None

    async def start_recording(self) -> None:
        await self._request(
            "POST", self._session_path("/appium/start_recording_screen"), json_body={"videoType": "h264"}
        )

    async def stop_recording(self) -> str | None:
        value = await self._request("POST", self._session_path("/appium/stop_recording_screen"), json_body={})
        return value if isinstance(value, str) and value else None

    async def syslog(self) -> str | None:
        value = await self._request("POST", self._session_path("/log"), json_body={"type": "syslog"})
        return json.dumps(value, ensure_ascii=False)[:2_000_000] if value is not None else None


def _touch_actions(params: dict[str, Any], mode: str) -> dict[str, Any]:
    x = int(params.get("x", 0))
    y = int(params.get("y", 0))
    actions: list[dict[str, Any]] = [
        {"type": "pointerMove", "duration": 0, "x": x, "y": y},
        {"type": "pointerDown", "button": 0},
    ]
    if mode == "swipe":
        actions.append(
            {
                "type": "pointerMove",
                "duration": max(100, int(params.get("duration_ms", 500))),
                "x": int(params.get("to_x", x)),
                "y": int(params.get("to_y", y)),
            }
        )
    actions.append({"type": "pointerUp", "button": 0})
    return {"type": "pointer", "id": "atp-touch", "parameters": {"pointerType": "touch"}, "actions": actions}


_safe_publish = partial(safe_publish_run_event, on_error_logger=logger)


async def _resolve_project_id(db: AsyncSession, case: TestCase) -> int | None:
    module_id = getattr(case, "module_id", None)
    if not isinstance(module_id, int):
        return None
    return (await db.execute(select(Module.project_id).where(Module.id == module_id))).scalar_one_or_none()


async def _upload_artifact(run_id: int, name: str, data: bytes, content_type: str) -> str | None:
    try:
        object_name = f"ios-artifacts/runs/{run_id}/{name}"
        await asyncio.to_thread(upload_bytes, object_name, data[:200_000_000], content_type)
        return presigned_url(object_name)
    except Exception:
        logger.warning("iOS artifact upload failed for run %s", run_id, exc_info=True)
        return None


async def run_ios_case(db: AsyncSession, run: TestRun, case: TestCase, extra_vars: dict) -> None:
    cfg = case.config or {}
    steps = cfg.get("steps", [])
    if not isinstance(steps, list) or not steps:
        run.status = RunStatus.error
        run.error_message = "iOS 用例未配置任何步骤"
        await db.commit()
        await _safe_publish(
            run.id,
            {"type": "completed", "run_id": run.id, "status": run.status.value, "error_message": run.error_message},
        )
        return
    project_id = await _resolve_project_id(db, case)
    step_collector = StepResultBatchCollector(db)
    device = await db.get(IosDevice, cfg.get("ios_device_id")) if cfg.get("ios_device_id") else None
    app = await db.get(IosApp, cfg.get("ios_app_id")) if cfg.get("ios_app_id") else None
    if app is not None and project_id is not None and app.project_id != project_id:
        run.status = RunStatus.error
        run.error_message = "IPA 资产不属于当前项目"
        await db.commit()
        await _safe_publish(
            run.id,
            {"type": "completed", "run_id": run.id, "status": run.status.value, "error_message": run.error_message},
        )
        return
    udid = str((device.udid if device else cfg.get("udid")) or "")
    server_url = str((device.appium_server_url if device else cfg.get("appium_server_url")) or "")
    if not udid or not server_url:
        run.status = RunStatus.error
        run.error_message = "未配置 iOS UDID 或 Appium 地址"
        await db.commit()
        await _safe_publish(
            run.id,
            {"type": "completed", "run_id": run.id, "status": run.status.value, "error_message": run.error_message},
        )
        return

    lease_token: str | None = None
    if device is not None:
        try:
            lease = await acquire_ios_device_lease(
                db,
                device.id,
                owner_id=getattr(run, "triggered_by", None),
                owner_label=f"ios-run:{run.id}",
                ttl_seconds=max(900, int(cfg.get("device_lease_ttl_seconds", 900))),
            )
            lease_token = lease.lease_token
            await db.commit()
        except (IosDeviceLeaseConflict, LookupError) as exc:
            run.status = RunStatus.failed
            run.error_message = f"iOS 设备租约冲突: {exc}"
            await db.commit()
            await _safe_publish(
                run.id,
                {"type": "completed", "run_id": run.id, "status": run.status.value, "error_message": run.error_message},
            )
            return

    client = IosAppiumClient(server_url, timeout=float(cfg.get("timeout_seconds", 30)))
    artifacts: dict[str, str] = {}
    passed = True
    has_ignored_failure = False
    retried_step_count = 0
    non_skipped_step_count = 0
    started = time.monotonic()
    run.status = RunStatus.running
    await db.commit()
    try:
        app_url = presigned_url(app.object_name, expires_seconds=900) if app is not None else cfg.get("app")
        await client.start_session(
            udid=udid,
            device_name=device.name if device else cfg.get("device_name"),
            platform_version=device.platform_version if device else cfg.get("platform_version"),
            bundle_id=app.bundle_id if app else cfg.get("bundle_id"),
            app=app_url,
        )
        if cfg.get("record_video"):
            try:
                await client.start_recording()
            except AppiumProtocolError:
                logger.info("iOS Appium server does not support screen recording", exc_info=True)
        aborted_after_index: int | None = None
        for index, step in enumerate(steps):
            from app.services.ios_step_autofill import resolve_step_for_platform

            step_started = time.monotonic()
            should_run_ios, resolved_step = resolve_step_for_platform(step, "ios")
            action = str(resolved_step.get("action", ""))
            name = str(resolved_step.get("name") or f"{action}_{index}")
            disabled = (
                step.get("disabled")
                or (step.get("params") or {}).get("disabled")
                or (resolved_step.get("params") or {}).get("disabled")
            )
            if not should_run_ios or disabled:
                skip_reason = "步骤已禁用" if disabled else "按平台配置跳过（execute_on 不包含 ios）"
                db.add(
                    StepResult(
                        run_id=run.id,
                        step_index=index,
                        name=name,
                        status=RunStatus.skipped,
                        duration_ms=0,
                        error_message=skip_reason,
                    )
                )
                await db.commit()
                await _safe_publish(
                    run.id,
                    {
                        "type": "step_result",
                        "run_id": run.id,
                        "step": {
                            "step_index": index,
                            "name": name,
                            "status": RunStatus.skipped.value,
                            "duration_ms": 0,
                            "error_message": skip_reason,
                            "screenshot_url": None,
                        },
                    },
                )
                continue
            params = _render_params(resolved_step.get("params") or {}, {**extra_vars, "UDID": udid})
            error_strategy = normalize_error_strategy(resolved_step)
            retry_count = parse_ui_retry_count(resolved_step)
            status = RunStatus.passed
            error_message = None
            response_data: dict[str, Any] | None = None
            screenshot_url = None
            should_abort = False

            is_image_step = action in {"click_image", "assert_image"}
            image_budget = float(resolved_step.get("timeout") or params.get("timeout") or 10.0)
            image_deadline = (time.monotonic() + image_budget) if is_image_step else None

            async def _ios_attempt() -> dict[str, Any]:
                try:
                    if is_image_step:
                        obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
                        if obj_name and not obj_name.startswith("data:image/"):
                            try:
                                safe_obj = validate_visual_template_object_name(obj_name, project_id)
                            except (PermissionError, ValueError) as exc:
                                return {"success": False, "error": f"E2201_INVALID_ARGS: {exc}"}
                            tpl_bytes = await asyncio.to_thread(read_bytes, safe_obj)
                        else:
                            raw_tpl = (
                                params.get("template_base64")
                                or params.get("image_base64")
                                or params.get("template")
                                or ""
                            )
                            if not raw_tpl:
                                return {"success": False, "error": "E2201_INVALID_ARGS: 缺少视觉模板"}
                            tpl_bytes = parse_image_template_bytes(str(raw_tpl))

                        last_frame: dict[str, bytes | None] = {"bytes": None}

                        async def _ios_cap() -> bytes | None:
                            b64 = await client.screenshot()
                            raw = base64.b64decode(b64) if b64 else None
                            last_frame["bytes"] = raw
                            return raw

                        remaining_timeout = (
                            max(0.2, image_deadline - time.monotonic()) if image_deadline is not None else image_budget
                        )
                        img_opts = (
                            params.get("image_options") if isinstance(params.get("image_options"), dict) else None
                        )
                        if action == "click_image":
                            diag = await locate_image_two_frame_stable(
                                _ios_cap,
                                tpl_bytes,
                                image_options=img_opts,
                                platform="ios",
                                timeout_seconds=remaining_timeout,
                            )
                            if diag.get("status") != "matched" or not diag.get("point"):
                                return {
                                    "success": False,
                                    "error": f"{diag.get('error_code') or 'E2005_IMAGE_NOT_MATCHED'}: {diag.get('reason')}",
                                    "data": {"image_match": diag},
                                }
                            pt = diag["point"]
                            tap_x, tap_y = int(pt[0]), int(pt[1])
                            # Convert Retina screenshot pixel coordinates to WDA logical window points
                            rect = await client.window_rect()
                            if rect and last_frame["bytes"]:
                                win_w = float(rect.get("width") or 0)
                                win_h = float(rect.get("height") or 0)
                                if win_w > 0 and win_h > 0:
                                    with Image.open(io.BytesIO(last_frame["bytes"])) as frame_img:
                                        pix_w, pix_h = frame_img.size
                                    if pix_w > 0 and pix_h > 0:
                                        tap_x = int(round(pt[0] * win_w / pix_w))
                                        tap_y = int(round(pt[1] * win_h / pix_h))
                            diag["pixel_point"] = pt
                            diag["logical_point"] = [tap_x, tap_y]
                            diag["tap_submitted"] = True
                            await client.execute_step("tap", {"x": tap_x, "y": tap_y})
                            return {"success": True, "data": {"image_match": diag, "clicked_point": [tap_x, tap_y]}}
                        match_mode = (
                            "not_exists" if str(params.get("match_mode") or "exists") == "not_exists" else "exists"
                        )
                        ok_img, diag = await assert_image_strict(
                            _ios_cap,
                            tpl_bytes,
                            match_mode=match_mode,
                            image_options=img_opts,
                            platform="ios",
                            timeout_seconds=remaining_timeout,
                        )
                        if not ok_img:
                            return {
                                "success": False,
                                "error": f"{diag.get('error_code') or 'E2004_ASSERT_IMAGE_FAILED'}: {diag.get('reason')}",
                                "data": {"image_match": diag},
                            }
                        return {"success": True, "data": {"image_match": diag}}

                    out = await client.execute_step(action, params)
                    if out.get("success") is False:
                        return {"success": False, "error": f"iOS 断言失败: {out}", "data": out}
                    return {"success": True, "data": out}
                except Exception as exc:
                    if is_wda_session_crash(exc):
                        logger.warning("WDA session crash detected on step %s, attempting self-healing...", index)
                        rec = await recover_wda_session(server_url, client.capabilities)
                        if rec.get("recovered"):
                            client.session_id = rec.get("session_id")
                            try:
                                out = await client.execute_step(action, params)
                                if out.get("success") is False:
                                    return {"success": False, "error": f"iOS 断言失败: {out}", "data": out}
                                return {"success": True, "data": out}
                            except Exception as retry_exc:
                                return {"success": False, "error": f"WDA 会话自愈后重试失败: {str(retry_exc)[:1000]}"}
                        return {"success": False, "error": f"WDA 会话崩溃且自愈失败: {rec.get('error')}"}
                    return {"success": False, "error": str(exc)[:2000]}

            step_exec, retry_meta = await execute_ui_step_with_retry(
                _ios_attempt, retry_count=retry_count, deadline=image_deadline
            )
            raw_out = step_exec.get("data")
            response_data = dict(raw_out) if isinstance(raw_out, dict) else {}
            if retry_meta.get("retried") or retry_count > 0:
                response_data["retry"] = retry_meta
            if step_exec.get("success"):
                if retry_meta.get("retried"):
                    retried_step_count += 1
                non_skipped_step_count += 1
            else:
                raw_err = str(step_exec.get("error") or "iOS 步骤执行失败")
                status, should_abort, affects_pass, outcome_meta = evaluate_step_failure_outcome(
                    strategy=error_strategy,
                    error_message=raw_err,
                    action=action,
                    platform="ios",
                )
                response_data["outcome"] = outcome_meta
                if outcome_meta.get("ignored_failure"):
                    has_ignored_failure = True
                    error_message = outcome_meta["skip_reason"]
                else:
                    error_message = raw_err
                    non_skipped_step_count += 1
                if affects_pass:
                    passed = False

            if cfg.get("capture_screenshot", True) or action == "screenshot":
                try:
                    screenshot = (response_data or {}).get("screenshot_base64") or await client.screenshot()
                    screenshot_url = await _upload_artifact(
                        run.id, f"step_{index}.png", base64.b64decode(screenshot), "image/png"
                    )
                except Exception:
                    logger.debug("iOS screenshot unavailable for run %s step %s", run.id, index, exc_info=True)
            if lease_token and device is not None:
                await heartbeat_ios_device_lease(db, device.id, lease_token)
            result = StepResult(
                run_id=run.id,
                step_index=index,
                name=name,
                status=status,
                duration_ms=int((time.monotonic() - step_started) * 1000),
                request_data={"action": action, "params": params},
                response_data=response_data or None,
                error_message=error_message,
                screenshot_url=screenshot_url,
            )
            await step_collector.add(result)
            await _safe_publish(
                run.id,
                {
                    "type": "step_result",
                    "run_id": run.id,
                    "step": {
                        "step_index": index,
                        "name": name,
                        "status": status.value,
                        "error_message": error_message,
                        "screenshot_url": screenshot_url,
                    },
                },
            )
            if should_abort:
                aborted_after_index = index + 1
                break
        if aborted_after_index is not None and aborted_after_index < len(steps):
            for skip_idx in range(aborted_after_index, len(steps)):
                skip_step = steps[skip_idx]
                skip_name = str(skip_step.get("name") or f"{skip_step.get('action', '')}_{skip_idx}")
                synthetic = build_synthetic_skipped_step(
                    run_id=run.id,
                    step_index=skip_idx,
                    step_name=skip_name,
                    reason=SKIP_REASON_UPSTREAM_ABORTED,
                )
                await step_collector.add(synthetic)
                await _safe_publish(
                    run.id,
                    {
                        "type": "step_result",
                        "run_id": run.id,
                        "step": {
                            "step_index": skip_idx,
                            "name": skip_name,
                            "status": RunStatus.skipped.value,
                            "error_message": SKIP_REASON_UPSTREAM_ABORTED,
                            "screenshot_url": None,
                        },
                    },
                )
        if cfg.get("record_video"):
            try:
                recording = await client.stop_recording()
                if recording:
                    artifacts["screen_recording"] = (
                        await _upload_artifact(run.id, "screen-recording.mp4", base64.b64decode(recording), "video/mp4")
                        or ""
                    )
            except AppiumProtocolError:
                pass
        try:
            logs = await client.syslog()
            if logs:
                artifacts["syslog"] = (
                    await _upload_artifact(run.id, "syslog.json", logs.encode("utf-8"), "application/json") or ""
                )
        except AppiumProtocolError:
            pass
        if passed and not non_skipped_step_count:
            run.status = RunStatus.skipped
            run.error_message = "全部步骤已跳过，没有执行有效步骤"
        else:
            run.status = RunStatus.passed if passed else RunStatus.failed
    except Exception as exc:
        run.status = RunStatus.error
        run.error_message = str(exc)[:2000]
    finally:
        try:
            await step_collector.flush()
        except Exception:
            logger.warning("Failed to flush iOS step results for run %s", run.id, exc_info=True)
        try:
            await client.quit()
        except Exception:
            logger.warning("Failed to quit Appium session for run %s", run.id, exc_info=True)
        try:
            await client.close()
        except Exception:
            logger.warning("Failed to close Appium HTTP client for run %s", run.id, exc_info=True)
        if lease_token and device is not None:
            try:
                await release_ios_device_lease(db, device.id, lease_token)
            except Exception:
                logger.warning("Failed to release iOS lease for run %s", run.id, exc_info=True)
        run.duration_ms = int((time.monotonic() - started) * 1000)
        run.result_summary = {
            **(run.result_summary or {}),
            "ios_artifacts": artifacts,
            "udid": udid,
            "appium_server_url": server_url,
            "has_ignored_failure": has_ignored_failure,
            "retried_step_count": retried_step_count,
            **({"warning": "all_steps_skipped"} if steps and non_skipped_step_count == 0 else {}),
        }
        await db.commit()
        await _safe_publish(
            run.id, {"type": "completed", "run_id": run.id, "status": run.status.value, "duration_ms": run.duration_ms}
        )


def _escape_predicate_value(value: str) -> str:
    return str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")


def _render_predicate_str(template: str, context: dict[str, Any]) -> str:
    rendered = template
    for key, item in context.items():
        token = "{{" + str(key) + "}}"
        if token in rendered:
            rendered = rendered.replace(token, _escape_predicate_value(str(item)))
    return rendered


def _render_params(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str):
        for key, item in context.items():
            value = value.replace("{{" + str(key) + "}}", str(item))
        return value
    if isinstance(value, dict):
        is_predicate = str(value.get("strategy") or "").strip().lower() == "predicate"
        rendered_dict: dict[str, Any] = {}
        for key, item in value.items():
            if is_predicate and key == "value" and isinstance(item, str):
                rendered_dict[key] = _render_predicate_str(item, context)
            else:
                rendered_dict[key] = _render_params(item, context)
        return rendered_dict
    if isinstance(value, list):
        return [_render_params(item, context) for item in value]
    return value
