"""Android 设备级执行前预检服务。

对选定设备检查在线/租约、应用映射、平台支持、定位器、变量及 Android 执行环境。
返回步骤级与设备级预检结果（步骤 ID、错误码、可修复提示）。
预检本身不操作业务 App。
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.apk import Apk
from app.models.case import TestCase
from app.models.device import Device, DeviceLease, DeviceStatus
from app.models.environment import Environment, EnvVariable
from app.models.ios import IosDevice
from app.models.project import Module
from app.schemas.android_precheck import (
    AndroidPrecheckResponse,
    AndroidPrecheckSummary,
    PrecheckItem,
    PrecheckScope,
    PrecheckStatus,
)
from app.core.encryption import decrypt_env_vars
from app.services.adb_service import adb_subprocess_kwargs
from app.services.android_agent.strict_replay import STRICT_ACTIONS, StrictStepError, validate_strict_step
from app.services.device_leases import lease_is_active
from app.services.device_resolution import DeviceResolutionError, resolve_device_async

logger = logging.getLogger(__name__)

VAR_PATTERN = re.compile(r"\{\{(\w+)\}\}")

_SUPPORTED_ACTIONS = {
    "click",
    "long_click",
    "swipe",
    "input",
    "press_key",
    "screenshot",
    "assert_text",
    "assert_element",
    "assert_visual_element",
    "click_image",
    "assert_image",
    "extract_by_ocr",
    "wait",
    "wait_until",
    "start_app",
    "stop_app",
    "rotate",
    "grant_permission",
    "revoke_permission",
    "network_profile",
    "background",
    "foreground",
}


def _extract_variables_from_value(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, str):
        for match in VAR_PATTERN.finditer(value):
            found.add(match.group(1))
    elif isinstance(value, dict):
        for v in value.values():
            found.update(_extract_variables_from_value(v))
    elif isinstance(value, list):
        for item in value:
            found.update(_extract_variables_from_value(item))
    return found


def _strip_unresolved_input(action: str, params: dict[str, Any]) -> dict[str, Any]:
    """预检不解析变量：输入值里的占位符不应被判为“未解析”。"""
    if action != "input":
        return params
    value = params.get("text", params.get("value", ""))
    if isinstance(value, str) and VAR_PATTERN.search(value):
        return {**params, "text": VAR_PATTERN.sub("x", value), "value": None}
    return params


def _check_adb_environment_state(serial: str) -> tuple[bool, str | None]:
    """安全检查 ADB 设备连通状态，不执行应用业务操作。"""
    if not shutil.which("adb"):
        return False, "ADB_UNAVAILABLE"
    try:
        proc = subprocess.run(
            ["adb", "-s", serial, "get-state"],
            capture_output=True,
            timeout=5,
            text=True,
            **adb_subprocess_kwargs(),
        )
        output = (proc.stdout or "").strip().lower() + (proc.stderr or "").strip().lower()
        if proc.returncode != 0:
            if "unauthorized" in output:
                return False, "DEVICE_UNAUTHORIZED"
            if "offline" in output:
                return False, "DEVICE_OFFLINE"
            return False, "DEVICE_ADB_ERROR"
        if "device" in output:
            return True, None
        if "unauthorized" in output:
            return False, "DEVICE_UNAUTHORIZED"
        if "offline" in output:
            return False, "DEVICE_OFFLINE"
        return False, "DEVICE_ADB_ERROR"
    except subprocess.TimeoutExpired:
        return False, "DEVICE_ADB_TIMEOUT"
    except (OSError, ValueError, subprocess.SubprocessError):
        logger.exception("ADB get-state failed for %s", serial)
        return False, "DEVICE_ADB_ERROR"


async def precheck_android_execution(
    db: AsyncSession,
    *,
    case: TestCase | None = None,
    device_id: int | None = None,
    device_serial: str | None = None,
    config: dict[str, Any] | None = None,
    steps: list[dict[str, Any]] | None = None,
    extra_vars: dict[str, Any] | None = None,
    env_id: int | None = None,
    project_id: int | None = None,
    ignore_lease_owner_id: int | None = None,
    ignore_lease_token: str | None = None,
    check_adb_environment: bool = True,
    strict_adb_environment: bool = False,
    api_layer: bool = False,
) -> AndroidPrecheckResponse:
    """对 Android 用例与选定设备进行执行前诊断。"""
    items: list[PrecheckItem] = []
    if case is not None and project_id is None and getattr(case, "module_id", None):
        module = await db.get(Module, case.module_id)
        project_id = module.project_id if module else None

    # 1. 配置合并
    merged_cfg: dict[str, Any] = {}
    if case and case.config:
        merged_cfg.update(case.config)
    if config:
        merged_cfg.update(config)

    # 步骤解析
    resolved_steps: list[dict[str, Any]]
    if steps is not None:
        resolved_steps = [s if isinstance(s, dict) else {} for s in steps]
    elif "steps" in merged_cfg and isinstance(merged_cfg["steps"], list):
        resolved_steps = [s if isinstance(s, dict) else {} for s in merged_cfg["steps"]]
    else:
        resolved_steps = []

    # 目标设备 ID / 序列号（显式传参 > extra_vars > config；单独覆盖 serial 时不混入旧 device_id）
    explicit_serial = str(device_serial).strip() if device_serial else None
    if device_id is not None or explicit_serial:
        target_device_id = device_id
        target_serial = explicit_serial
    else:
        from app.services.device_resolution import extract_target_device_spec

        target_device_id, target_serial = extract_target_device_spec(merged_cfg, extra_vars)

    target_device_id, target_serial = await _check_device(
        db,
        items,
        target_device_id,
        target_serial,
        ignore_lease_owner_id=ignore_lease_owner_id,
        ignore_lease_token=ignore_lease_token,
        check_adb_environment=check_adb_environment,
        strict_adb_environment=strict_adb_environment,
        api_layer=api_layer,
    )
    await _check_apk(db, items, merged_cfg.get("apk_id"), project_id)
    available_vars = await _available_variables(db, items, extra_vars, env_id, project_id)
    android_steps = _resolve_android_steps(resolved_steps)
    _check_variables(items, android_steps, available_vars)
    _check_steps(items, android_steps, merged_cfg.get("strict_replay") is True, project_id)

    # 6. 统计与汇总
    total_steps = len(android_steps)
    step_fail_indices = {
        item.step_index for item in items if item.step_index is not None and item.status == PrecheckStatus.FAIL
    }
    step_warn_indices = {
        item.step_index for item in items if item.step_index is not None and item.status == PrecheckStatus.WARNING
    }
    failed_steps = len(step_fail_indices)
    warning_steps = len(step_warn_indices - step_fail_indices)
    passed_steps = max(0, total_steps - failed_steps)
    has_blocking_issue = any(item.status == PrecheckStatus.FAIL for item in items)
    ok = not has_blocking_issue and total_steps > 0

    summary = AndroidPrecheckSummary(
        total_steps=total_steps,
        passed_steps=passed_steps,
        failed_steps=failed_steps,
        warning_steps=warning_steps,
        has_blocking_issue=has_blocking_issue,
    )

    return AndroidPrecheckResponse(
        ok=ok,
        device_id=target_device_id,
        device_serial=target_serial,
        platform="android",
        summary=summary,
        items=items,
    )


async def _check_device(
    db: AsyncSession,
    items: list[PrecheckItem],
    target_device_id: int | None,
    target_serial: str | None,
    *,
    ignore_lease_owner_id: int | None,
    ignore_lease_token: str | None,
    check_adb_environment: bool,
    strict_adb_environment: bool,
    api_layer: bool,
) -> tuple[int | None, str | None]:
    device: Device | None = None
    if not target_device_id and not target_serial:
        items.append(
            PrecheckItem(
                scope=PrecheckScope.device,
                status=PrecheckStatus.FAIL,
                code="MISSING_DEVICE_SERIAL",
                message="未指定 Android 目标设备序列号",
                suggestion="请在用例配置或预检请求中选择目标 Android 设备",
            )
        )
    else:
        try:
            device = await resolve_device_async(
                db,
                device_id=target_device_id,
                serial=target_serial,
                require_claimed=False,
            )
        except DeviceResolutionError as exc:
            if exc.code == "device_serial_ambiguous":
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.device,
                        status=PrecheckStatus.FAIL,
                        code="DEVICE_SERIAL_AMBIGUOUS",
                        message=exc.message,
                        suggestion="多个节点存在同序列号设备，请重新选择具体设备并保存",
                    )
                )
            elif exc.code == "device_identity_mismatch":
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.device,
                        status=PrecheckStatus.FAIL,
                        code="DEVICE_IDENTITY_MISMATCH",
                        message=exc.message,
                        suggestion="设备 ID 与序列号不一致，请重新选择目标设备",
                    )
                )
            else:
                ios_device = None
                if target_serial:
                    ios_res = await db.execute(select(IosDevice).where(IosDevice.udid == target_serial))
                    ios_device = ios_res.scalar_one_or_none()
                if ios_device is not None:
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.platform,
                            status=PrecheckStatus.FAIL,
                            code="UNSUPPORTED_PLATFORM",
                            message=f"设备 {target_serial} 为 iOS 平台设备，Android 低代码用例不支持在该设备上执行",
                            suggestion="请选择已注册且在线的 Android 设备",
                        )
                    )
                else:
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.device,
                            status=PrecheckStatus.FAIL,
                            code="DEVICE_NOT_FOUND",
                            message=exc.message,
                            suggestion="设备未在平台登记，请前往「设备管理」扫描并添加该设备",
                        )
                    )

        if device is not None:
            target_device_id = getattr(device, "id", None) or target_device_id
            target_serial = device.serial
            from app.core.config import settings

            dev_worker_id = (getattr(device, "worker_id", None) or "").strip()
            is_client_owned = getattr(device, "connection_mode", None) == "client_owned" or dev_worker_id.startswith(
                "client:"
            )
            worker_mode = settings.ANDROID_MULTI_NODE_ENABLED or settings.ADB_SCAN_MODE.strip().lower() == "worker"

            if is_client_owned:
                client_id = (getattr(device, "client_id", None) or "").strip()
                if not client_id and dev_worker_id.startswith("client:"):
                    client_id = dev_worker_id.removeprefix("client:").strip()
                if not client_id:
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.device,
                            status=PrecheckStatus.FAIL,
                            code="DEVICE_UNCLAIMED",
                            message=f"设备 {device.serial} 尚未绑定桌面客户端节点",
                            suggestion="请打开 ATP-Desktop 客户端连接该设备后再执行",
                        )
                    )
                elif api_layer:
                    from app.models.desktop_client import ClientNode, ClientNodeStatus

                    node = (
                        await db.execute(select(ClientNode).where(ClientNode.client_id == client_id))
                    ).scalar_one_or_none()
                    if node is None or node.status != ClientNodeStatus.online.value:
                        items.append(
                            PrecheckItem(
                                scope=PrecheckScope.environment,
                                status=PrecheckStatus.FAIL,
                                code="WORKER_OFFLINE",
                                message=f"设备所属桌面端 '{client_id}' 当前处于离线状态",
                                suggestion="请打开 ATP-Desktop 客户端并确认已登录且设备在线",
                            )
                        )
            elif settings.ANDROID_MULTI_NODE_ENABLED:
                if not dev_worker_id:
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.device,
                            status=PrecheckStatus.FAIL,
                            code="DEVICE_UNCLAIMED",
                            message=f"设备 {device.serial} 尚未认领归属节点",
                            suggestion="请前往「设备管理」将该设备认领到对应 ADB 节点后再执行",
                        )
                    )
                elif api_layer:
                    from app.services.android_worker_registry import AndroidWorkerRegistryError, get_android_worker

                    try:
                        worker_info = await get_android_worker(dev_worker_id)
                        if not worker_info:
                            items.append(
                                PrecheckItem(
                                    scope=PrecheckScope.environment,
                                    status=PrecheckStatus.FAIL,
                                    code="WORKER_OFFLINE",
                                    message=f"设备所属节点 '{dev_worker_id}' 当前处于离线状态",
                                    suggestion="请启动目标工位上的 Android Worker 并确认心跳正常",
                                )
                            )
                        elif worker_info.get("adb_ok") is False:
                            items.append(
                                PrecheckItem(
                                    scope=PrecheckScope.environment,
                                    status=PrecheckStatus.FAIL,
                                    code="ADB_UNAVAILABLE",
                                    message=f"节点 '{dev_worker_id}' 上报本机 ADB 不可用",
                                    suggestion="请检查目标节点主机是否已安装并配置 platform-tools (adb)",
                                )
                            )
                    except AndroidWorkerRegistryError:
                        items.append(
                            PrecheckItem(
                                scope=PrecheckScope.environment,
                                status=PrecheckStatus.FAIL,
                                code="WORKER_REGISTRY_UNAVAILABLE",
                                message="无法连接 Android Worker 注册中心校验节点在线状态",
                                suggestion="请检查 Redis 服务连通性后重试",
                            )
                        )
            # 设备在线状态
            if device.status == DeviceStatus.offline:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.device,
                        status=PrecheckStatus.FAIL,
                        code="DEVICE_OFFLINE",
                        message=f"设备 {target_serial} 当前处于离线状态",
                        suggestion="请检查设备 USB 或局域网连接，并确认已开启开发者选项与 USB 调试",
                    )
                )

            # 设备租约检查
            lease_res = await db.execute(select(DeviceLease).where(DeviceLease.device_id == device.id))
            lease = lease_res.scalar_one_or_none()
            now = datetime.now(timezone.utc)
            if lease is not None and lease_is_active(lease, now):
                is_mine = False
                if ignore_lease_token and lease.lease_token == ignore_lease_token:
                    is_mine = True
                elif ignore_lease_owner_id is not None and lease.owner_id == ignore_lease_owner_id:
                    is_mine = True

                if not is_mine:
                    expires_str = lease.expires_at.strftime("%Y-%m-%d %H:%M:%S")
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.device,
                            status=PrecheckStatus.FAIL,
                            code="DEVICE_LEASE_CONFLICT",
                            message=f"设备 {target_serial} 当前已被任务 [{lease.owner_label}] 占用",
                            suggestion=f"请等待前序任务完成（租约预计至 {expires_str} 到期），或由任务发起人/管理员释放租约",
                        )
                    )

            # 环境层 ADB 状态检查（API 层处于远程 Worker 或客户端托管模式时不在 Backend 容器本机调 adb）
            should_run_local_adb = check_adb_environment and not (api_layer and (worker_mode or is_client_owned))
            if should_run_local_adb and device.status != DeviceStatus.offline:
                adb_ok, adb_code = await asyncio.to_thread(_check_adb_environment_state, target_serial)
                if not adb_ok:
                    if adb_code in {"ADB_UNAVAILABLE", "DEVICE_ADB_TIMEOUT", "DEVICE_ADB_ERROR"}:
                        items.append(
                            PrecheckItem(
                                scope=PrecheckScope.environment,
                                status=PrecheckStatus.FAIL if strict_adb_environment else PrecheckStatus.WARNING,
                                code=adb_code or "DEVICE_ADB_ERROR",
                                message=f"无法确认设备 {target_serial} 的 ADB 连通状态",
                                suggestion="请检查执行环境是否安装 adb，且设备已连接并授权 USB 调试",
                            )
                        )
                    if adb_code == "DEVICE_UNAUTHORIZED":
                        items.append(
                            PrecheckItem(
                                scope=PrecheckScope.environment,
                                status=PrecheckStatus.FAIL,
                                code="DEVICE_UNAUTHORIZED",
                                message=f"设备 {target_serial} 未获得 USB 调试授权",
                                suggestion="请点亮设备屏幕并在弹出的“允许 USB 调试”对话框中勾选允许",
                            )
                        )
                    elif adb_code == "DEVICE_OFFLINE":
                        items.append(
                            PrecheckItem(
                                scope=PrecheckScope.environment,
                                status=PrecheckStatus.FAIL,
                                code="DEVICE_OFFLINE",
                                message=f"ADB 通讯显示设备 {target_serial} 处于 offline 状态",
                                suggestion="请尝试重新插拔 USB 数据线或重启设备的 adbd 服务",
                            )
                        )

    return target_device_id, target_serial


async def _check_apk(db: AsyncSession, items: list[PrecheckItem], apk_id: Any, project_id: int | None) -> None:
    if apk_id is not None:
        try:
            apk_id_int = int(apk_id)
            apk_res = await db.execute(select(Apk).where(Apk.id == apk_id_int))
            apk = apk_res.scalar_one_or_none()
            if apk is None:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.app,
                        status=PrecheckStatus.FAIL,
                        code="APK_NOT_FOUND",
                        message=f"关联的安装包 (ID: {apk_id_int}) 不存在",
                        suggestion="请在用例配置中重新选择有效 APK，或在安装包列表中重新上传",
                    )
                )
            else:
                if project_id is not None and apk.project_id != project_id:
                    apk_name = getattr(apk, "filename", str(apk.id))
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.app,
                            status=PrecheckStatus.FAIL,
                            code="APK_PROJECT_MISMATCH",
                            message=f"安装包 {apk_name} 所属项目 (ID: {apk.project_id}) 与当前项目不匹配",
                            suggestion="请选择属于当前项目的安装包",
                        )
                    )
        except (ValueError, TypeError):
            items.append(
                PrecheckItem(
                    scope=PrecheckScope.app,
                    status=PrecheckStatus.FAIL,
                    code="INVALID_APK_ID",
                    message=f"无效的 APK ID 格式: {apk_id}",
                    suggestion="请重新在用例配置中绑定安装包",
                )
            )


async def _available_variables(
    db: AsyncSession,
    items: list[PrecheckItem],
    extra_vars: dict[str, Any] | None,
    env_id: int | None,
    project_id: int | None,
) -> set[str]:
    available_vars: set[str] = {"DEVICE_SERIAL"}
    if extra_vars:
        available_vars.update(str(k) for k in extra_vars.keys())

    if env_id is not None:
        env = await db.get(Environment, env_id)
        if env is None or (project_id is not None and env.project_id != project_id):
            items.append(
                PrecheckItem(
                    scope=PrecheckScope.environment,
                    status=PrecheckStatus.FAIL,
                    code="INVALID_ENVIRONMENT",
                    message="环境不存在或不属于当前项目",
                    suggestion="请选择当前项目下的有效环境",
                )
            )
        else:
            env_vars_res = await db.execute(select(EnvVariable).where(EnvVariable.env_id == env_id))
            decrypted_vars = decrypt_env_vars(env_vars_res.scalars().all())
            available_vars.update(decrypted_vars.keys())

    return available_vars


def _resolve_android_steps(resolved_steps: list[dict[str, Any]]) -> list[tuple[int, dict]]:
    from app.services.ios_step_autofill import resolve_step_for_platform

    android_steps: list[tuple[int, dict]] = []
    for idx, raw_step in enumerate(resolved_steps, start=1):
        if not isinstance(raw_step, dict):
            continue
        raw_params = raw_step.get("params")
        if bool(raw_step.get("disabled")) or (isinstance(raw_params, dict) and bool(raw_params.get("disabled"))):
            continue
        should_run, plat_step = resolve_step_for_platform(raw_step, "android")
        if should_run:
            android_steps.append((idx, plat_step))

    return android_steps


def _check_variables(
    items: list[PrecheckItem], android_steps: list[tuple[int, dict]], available_vars: set[str]
) -> None:
    # 扫描步骤中的 {{VAR}}（按执行顺序预先登记前序 extract_by_ocr 产出的 save_as/var_name）
    declared_runtime_vars = set(available_vars)
    for idx, step in android_steps:
        step_id = str(step.get("id") or idx)
        step_action = step.get("action")
        raw_step_params = step.get("params")
        step_params: dict[str, Any] = raw_step_params if isinstance(raw_step_params, dict) else {}
        normalized_action = str(step_action or "").strip().lower()
        step_check_target = step
        save_var = ""
        if normalized_action == "extract_by_ocr":
            save_var = str(step_params.get("save_as") or step_params.get("var_name") or "").strip()
            # save_as / var_name 本身是输出变量名，不把参数中非 {{VAR}} 混淆为未定义引用
        step_vars = _extract_variables_from_value(step_check_target)
        undefined = [v for v in sorted(step_vars) if v not in declared_runtime_vars]
        for var_name in undefined:
            items.append(
                PrecheckItem(
                    scope=PrecheckScope.variable,
                    status=PrecheckStatus.WARNING,
                    code="UNDEFINED_VARIABLE",
                    step_index=idx,
                    step_id=step_id,
                    step_action=step_action,
                    message=f"步骤 {idx} [{step.get('name', '')}] 引用了未在运行变量或环境中声明的变量: {{{{{var_name}}}}}",
                    suggestion=f"请在所属环境配置变量 {var_name}，或在执行参数 extra_vars 中提供该变量值",
                )
            )
        if save_var and "{{" not in save_var:
            declared_runtime_vars.add(save_var)


def _check_steps(
    items: list[PrecheckItem], android_steps: list[tuple[int, dict]], strict_replay: bool, project_id: int | None
) -> None:
    if not android_steps:
        items.append(
            PrecheckItem(
                scope=PrecheckScope.step,
                status=PrecheckStatus.FAIL,
                code="EMPTY_STEPS",
                message="用例未配置任何可在 Android 端执行的低代码步骤",
                suggestion="请添加至少一个 Android 低代码步骤后再进行预检或执行",
            )
        )

    for idx, step in android_steps:
        step_id = str(step.get("id") or idx)
        action_raw = step.get("action")
        action = str(action_raw or "").strip().lower()
        name = step.get("name") or f"步骤 {idx}"
        params = step.get("params") or {}
        if not isinstance(params, dict):
            params = {}

        if not action or action not in _SUPPORTED_ACTIONS:
            items.append(
                PrecheckItem(
                    scope=PrecheckScope.step,
                    status=PrecheckStatus.FAIL,
                    code="UNSUPPORTED_ACTION",
                    step_index=idx,
                    step_id=step_id,
                    step_action=action or "unknown",
                    message=f"步骤 {idx} [{name}] 使用了不支持的操作类型: {action_raw}",
                    suggestion="请修改步骤操作类型为系统支持的操作（如 click, swipe, input, press_key, wait, assert_text 等）",
                )
            )
            continue

        if strict_replay and action not in {"click_image", "assert_image", "extract_by_ocr"}:
            # 严格回放：步骤参数按执行器同一套规则校验（占位符在执行时才解析，这里只看结构）。
            try:
                validate_strict_step(action, _strip_unresolved_input(action, params))
            except StrictStepError as exc:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code=f"STRICT_{exc.code.upper()}",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 不满足严格回放要求：{exc.message}",
                        suggestion="严格回放只接受唯一精确定位、无坐标兜底的步骤；请补全定位条件或关闭严格回放",
                    )
                )
                continue
            if action in STRICT_ACTIONS:
                continue
        elif action == "wait_until":
            items.append(
                PrecheckItem(
                    scope=PrecheckScope.step,
                    status=PrecheckStatus.FAIL,
                    code="WAIT_UNTIL_REQUIRES_STRICT",
                    step_index=idx,
                    step_id=step_id,
                    step_action=action,
                    message=f"步骤 {idx} [{name}] 条件等待仅在严格回放模式下可用",
                    suggestion="请在用例配置中开启严格回放，或改用固定时长等待",
                )
            )
            continue

        if action == "click":
            res_id = params.get("resourceId") or params.get("resource_id")
            text = params.get("text")
            desc = params.get("contentDesc") or params.get("content_desc")
            xpath = params.get("xpath")
            has_coords = params.get("x") is not None and params.get("y") is not None
            if not (res_id or text or desc or xpath or has_coords):
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_LOCATOR",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 缺少点击定位参数",
                        suggestion="请配置 text、resourceId、contentDesc、xpath 或点击坐标 (x, y)",
                    )
                )

        elif action == "long_click":
            res_id = params.get("resourceId") or params.get("resource_id")
            text = params.get("text")
            desc = params.get("contentDesc") or params.get("content_desc")
            xpath = params.get("xpath")
            has_coords = params.get("x") is not None and params.get("y") is not None
            if not (res_id or text or desc or xpath or has_coords):
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_LOCATOR",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 缺少长按定位参数",
                        suggestion="请配置定位属性或长按坐标 (x, y)",
                    )
                )

        elif action == "swipe":
            direction = params.get("direction")
            coords = [params.get(k) for k in ("x1", "y1", "x2", "y2")]
            alt_coords = [params.get(k) for k in ("startX", "startY", "endX", "endY")]
            has_coords = all(v is not None for v in coords) or all(v is not None for v in alt_coords)
            if direction:
                if str(direction).lower() not in {"up", "down", "left", "right"}:
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.step,
                            status=PrecheckStatus.FAIL,
                            code="INVALID_SWIPE_DIRECTION",
                            step_index=idx,
                            step_id=step_id,
                            step_action=action,
                            message=f"步骤 {idx} [{name}] 滑动方向无效: {direction}",
                            suggestion="滑动方向仅支持 up、down、left、right",
                        )
                    )
            elif not has_coords:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_LOCATOR",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 缺少滑动参数",
                        suggestion="请配置有效 direction (up/down/left/right) 或完整的滑动起止坐标 (x1, y1, x2, y2)",
                    )
                )

        elif action == "input":
            val = params.get("text") if "text" in params else params.get("value")
            if val is None:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_INPUT_CONTENT",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 缺少输入文本内容",
                        suggestion="请在步骤参数中填写 text 或 value 字段",
                    )
                )

        elif action == "press_key":
            key = params.get("key")
            if not key or not str(key).strip():
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_KEY",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 缺少按键名称",
                        suggestion="请在步骤参数中指定 key (如 HOME, BACK, ENTER 等)",
                    )
                )

        elif action in {"start_app", "stop_app", "foreground"}:
            pkg = params.get("package")
            if not pkg or not str(pkg).strip():
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_PACKAGE",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 缺少目标应用包名",
                        suggestion="请在步骤参数中指定 package；执行器不会继承用例级包名",
                    )
                )

        elif action in {"grant_permission", "revoke_permission"}:
            pkg = params.get("package")
            perm = params.get("permission")
            if not pkg or not perm:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_PERMISSION_PARAMS",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 权限操作缺少 package 或 permission",
                        suggestion="请指定 package 和 permission",
                    )
                )

        elif action == "rotate":
            ori = str(params.get("orientation", "portrait")).lower()
            if ori not in {"portrait", "landscape", "reverse_portrait", "reverse_landscape"}:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="INVALID_ORIENTATION",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 屏幕方向未知: {ori}",
                        suggestion="屏幕方向仅支持 portrait、landscape、reverse_portrait、reverse_landscape",
                    )
                )

        elif action == "network_profile":
            prof = str(params.get("profile", "normal")).lower()
            if prof not in {"normal", "wifi_off", "data_off", "offline"}:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="INVALID_NETWORK_PROFILE",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 网络配置未知: {prof}",
                        suggestion="网络配置仅支持 normal、wifi_off、data_off、offline",
                    )
                )

        elif action == "assert_text":
            txt = params.get("text")
            if txt is None or not str(txt).strip():
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_ASSERT_TEXT",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 文本断言缺少预期文本",
                        suggestion="请在步骤参数中指定预期文本 text",
                    )
                )

        elif action == "assert_element":
            if not any(
                str(params.get(key) or "").strip()
                for key in (
                    "resourceId",
                    "resource_id",
                    "contentDesc",
                    "content_desc",
                    "text",
                    "className",
                    "class_name",
                )
            ):
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_ASSERT_ELEMENT",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 元素断言缺少定位条件",
                        suggestion="请配置 resourceId、text、contentDesc 或 className",
                    )
                )

        elif action == "assert_visual_element":
            expected_text = params.get("expected_text") or params.get("text")
            image_template = params.get("image_template") or params.get("template_image")
            if not expected_text and not image_template:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_VISUAL_PARAMS",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 视觉断言缺少预期文本或图像模板",
                        suggestion="请配置 expected_text 或 image_template",
                    )
                )

        elif action in {"click_image", "assert_image"}:
            obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
            inline_tpl = str(
                params.get("template_base64") or params.get("image_base64") or params.get("template") or ""
            ).strip()
            has_tpl = bool(obj_name or inline_tpl)
            if not has_tpl:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="MISSING_VISUAL_TEMPLATE",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 缺少图像模板",
                        suggestion="请框选截取图像模板或填写 image_object_name",
                    )
                )
            elif obj_name and not obj_name.startswith("data:image/"):
                if project_id is not None:
                    from app.services.strict_image_matcher import validate_visual_template_object_name

                    try:
                        validate_visual_template_object_name(obj_name, project_id)
                    except (PermissionError, ValueError) as exc:
                        items.append(
                            PrecheckItem(
                                scope=PrecheckScope.step,
                                status=PrecheckStatus.FAIL,
                                code="INVALID_VISUAL_TEMPLATE",
                                step_index=idx,
                                step_id=step_id,
                                step_action=action,
                                message=f"步骤 {idx} [{name}] 视觉模板路径无效: {exc}",
                                suggestion="请确认模板对象属于当前项目且路径合法",
                            )
                        )
            else:
                from app.services.visual_assertion import parse_image_template_bytes

                raw_inline = obj_name if obj_name.startswith("data:image/") else inline_tpl
                try:
                    parse_image_template_bytes(raw_inline)
                except Exception as exc:
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.step,
                            status=PrecheckStatus.FAIL,
                            code="INVALID_VISUAL_TEMPLATE",
                            step_index=idx,
                            step_id=step_id,
                            step_action=action,
                            message=f"步骤 {idx} [{name}] 视觉模板图像格式无效: {exc}",
                            suggestion="请重新截取或上传有效的 PNG/JPEG 模板图",
                        )
                    )

        elif action == "extract_by_ocr":
            from app.services.ocr_service import apply_ocr_extract_rule, parse_normalized_region

            if parse_normalized_region(params.get("region")) is None:
                items.append(
                    PrecheckItem(
                        scope=PrecheckScope.step,
                        status=PrecheckStatus.FAIL,
                        code="INVALID_OCR_REGION",
                        step_index=idx,
                        step_id=step_id,
                        step_action=action,
                        message=f"步骤 {idx} [{name}] 缺少合法的 OCR 提取区域",
                        suggestion="请在画布中框选归一化区域 [x1, y1, x2, y2]",
                    )
                )
            elif params.get("pattern") or isinstance(params.get("extract_rule"), dict):
                try:
                    apply_ocr_extract_rule("sample", params.get("extract_rule"), pattern=params.get("pattern"))
                except ValueError as exc:
                    items.append(
                        PrecheckItem(
                            scope=PrecheckScope.step,
                            status=PrecheckStatus.FAIL,
                            code="INVALID_OCR_PATTERN",
                            step_index=idx,
                            step_id=step_id,
                            step_action=action,
                            message=f"步骤 {idx} [{name}] OCR 正则表达式无效: {exc}",
                            suggestion="请调整安全简洁的正则表达式并避免嵌套量词",
                        )
                    )
