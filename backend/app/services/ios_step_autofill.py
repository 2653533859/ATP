"""Cross-platform step override resolution and conservative Android -> iOS step autofill."""

from __future__ import annotations

import copy
from typing import Any

_IOS_ONLY_UNSUPPORTED_ANDROID_ACTIONS = frozenset(
    {
        "grant_permission",
        "revoke_permission",
        "network_profile",
        "rotate",
        "background",
        "foreground",
        "extract_by_ocr",
    }
)


def resolve_step_for_platform(step_def: dict[str, Any], platform: str) -> tuple[bool, dict[str, Any]]:
    """Apply optional ``execute_on`` filtering and ``platform_overrides`` onto an ATP step dict."""
    target = str(platform or "android").strip().lower()
    raw_exec_on = step_def.get("execute_on")
    if isinstance(raw_exec_on, list) and raw_exec_on:
        normalized_platforms = {str(item or "").strip().lower() for item in raw_exec_on if str(item or "").strip()}
        if normalized_platforms and target not in normalized_platforms:
            return False, step_def

    resolved = copy.deepcopy(step_def)
    overrides = step_def.get("platform_overrides")
    if isinstance(overrides, dict):
        plat_override = overrides.get(target)
        if isinstance(plat_override, dict) and plat_override:
            override_action = plat_override.get("_action")
            if isinstance(override_action, str) and override_action.strip():
                resolved["action"] = override_action.strip().lower()
            params = dict(resolved.get("params") or {})
            for key, value in plat_override.items():
                if key != "_action" and value is not None:
                    params[key] = value
            resolved["params"] = params
    return True, resolved


def _escape_predicate_literal(value: str) -> str:
    return str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")


def _try_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return None


def _try_float(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def autofill_android_steps_to_ios(
    steps: list[dict[str, Any]],
    *,
    ios_bundle_id: str | None = None,
    app_mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Conservatively convert Android low-code steps into iOS-ready steps with explicit blockers."""
    bundle_fallback = (ios_bundle_id or "").strip()
    mapping = {str(k).strip(): str(v).strip() for k, v in (app_mapping or {}).items() if str(k).strip()}

    converted_steps: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    warnings: list[str] = []
    ready_count = 0
    converted_count = 0
    excluded_count = 0

    for idx, raw_step in enumerate(steps or [], start=1):
        if not isinstance(raw_step, dict):
            continue
        step = copy.deepcopy(raw_step)
        action = str(step.get("action") or "").strip().lower()
        name = str(step.get("name") or f"Step {idx}").strip()
        params = dict(step.get("params") or {})

        enabled, resolved = resolve_step_for_platform(step, "ios")
        if (
            not enabled
            or step.get("disabled")
            or params.get("disabled")
            or (resolved.get("params") or {}).get("disabled")
        ):
            excluded_count += 1
            step.pop("ios_preview", None)
            converted_steps.append(step)
            continue
        step.pop("ios_preview", None)
        overrides = step.get("platform_overrides")
        manual = overrides.get("ios") if isinstance(overrides, dict) else None
        if isinstance(manual, dict) and (manual.get("_action") or (manual.get("strategy") and manual.get("value"))):
            step["ios_preview"] = {"action": resolved["action"], "name": name, "params": resolved["params"]}
            ready_count += 1
            converted_count += 1
            converted_steps.append(step)
            continue

        if action in _IOS_ONLY_UNSUPPORTED_ANDROID_ACTIONS:
            excluded_count += 1
            step["execute_on"] = ["android"]
            blockers.append(
                {
                    "step_index": idx,
                    "step_name": name,
                    "action": action,
                    "reason": f"动作 `{action}` 为 Android 专属系统能力，iOS 端不支持，已设为仅 Android 执行",
                }
            )
            converted_steps.append(step)
            continue

        ios_override: dict[str, Any] = {}
        ios_action = action
        ios_params: dict[str, Any] = {}
        unconvertible = False

        if action in {"click", "long_click", "input", "assert_element"}:
            res_id = str(params.get("resourceId") or params.get("resource_id") or "").strip()
            desc = str(params.get("contentDesc") or params.get("content_desc") or "").strip()
            text = str(params.get("targetText") or params.get("text") or "").strip()
            xpath = str(params.get("xpath") or "").strip()
            if action == "input":
                text = str(params.get("targetText") or params.get("target_text") or "").strip()
                input_text = params.get("text", params.get("value", ""))
                input_clear = bool(params.get("clear", False))
                ios_params["text"] = input_text
                ios_params["clear"] = input_clear

            if action == "long_click":
                px, py = _try_int(params.get("x")), _try_int(params.get("y"))
                if px is not None and py is not None:
                    ios_action = "tap"
                    ios_params = {"x": px, "y": py}
                    ios_override = {"_action": "tap", "x": px, "y": py}
                    converted_count += 1
                    blockers.append(
                        {
                            "step_index": idx,
                            "step_name": name,
                            "action": action,
                            "reason": "iOS 执行器暂不支持 long_click，已暂退化为坐标 tap，请按需改为仅 Android 或在 iOS 端调优",
                        }
                    )
                else:
                    unconvertible = True
                    blockers.append(
                        {
                            "step_index": idx,
                            "step_name": name,
                            "action": action,
                            "reason": "iOS 执行器暂不支持 long_click，建议设为仅 Android 执行",
                        }
                    )
            elif desc:
                ios_override = {"strategy": "accessibility_id", "value": desc}
                ready_count += 1
                converted_count += 1
            elif text:
                escaped = _escape_predicate_literal(text)
                ios_override = {"strategy": "predicate", "value": f'label == "{escaped}" OR name == "{escaped}"'}
                ready_count += 1
                converted_count += 1
            elif res_id:
                short_id = res_id.split(":id/", 1)[1] if ":id/" in res_id else res_id
                ios_override = {"strategy": "accessibility_id", "value": short_id}
                converted_count += 1
                if ":id/" in res_id:
                    blockers.append(
                        {
                            "step_index": idx,
                            "step_name": name,
                            "action": action,
                            "reason": f"Android resource-id ({res_id}) 已剥离包名前缀为 `{short_id}`，请核对 iOS Accessibility ID",
                        }
                    )
                else:
                    ready_count += 1
            elif xpath:
                ios_override = {"strategy": "xpath", "value": xpath}
                warnings.append(f"步骤 {idx} [{name}] 已保留 xpath 定位器，建议核对 iOS 节点层级差异")
                ready_count += 1
                converted_count += 1
            elif action == "click" and _try_int(params.get("x")) is not None and _try_int(params.get("y")) is not None:
                px, py = int(float(params["x"])), int(float(params["y"]))
                ios_action = "tap"
                ios_params = {"x": px, "y": py}
                ios_override = {"_action": "tap", "x": px, "y": py}
                warnings.append(f"步骤 {idx} [{name}] 缺少语义属性，已回退为坐标 tap")
                ready_count += 1
                converted_count += 1
            else:
                unconvertible = True
                blockers.append(
                    {
                        "step_index": idx,
                        "step_name": name,
                        "action": action,
                        "reason": "缺少可映射到 iOS 的定位属性（contentDesc/text/resourceId/xpath）或坐标非静态数值",
                    }
                )
            if action == "input" and not unconvertible and ios_override:
                ios_override["text"] = ios_params["text"]
                ios_override["clear"] = ios_params["clear"]
            ios_params = {**ios_params, **ios_override}
            ios_params.pop("_action", None)

        elif action in {"start_app", "stop_app"}:
            android_pkg = str(params.get("package") or "").strip()
            mapped_bundle = mapping.get(android_pkg) or bundle_fallback or str(params.get("bundle_id") or "").strip()
            if mapped_bundle:
                ios_override = {"bundle_id": mapped_bundle}
                ios_params = {"bundle_id": mapped_bundle}
                ready_count += 1
                converted_count += 1
            else:
                unconvertible = True
                blockers.append(
                    {
                        "step_index": idx,
                        "step_name": name,
                        "action": action,
                        "reason": f"缺少与 Android 包名 `{android_pkg or '-'}` 对应的 iOS bundle_id",
                    }
                )

        elif action == "press_key":
            key = str(params.get("key") or "").strip().upper()
            if key == "BACK":
                ios_action = "back"
                ios_override = {"_action": "back"}
                ios_params = {}
                ready_count += 1
                converted_count += 1
            elif key == "HOME":
                ios_action = "home"
                ios_override = {"_action": "home"}
                ios_params = {}
                ready_count += 1
                converted_count += 1
            else:
                unconvertible = True
                blockers.append(
                    {
                        "step_index": idx,
                        "step_name": name,
                        "action": action,
                        "reason": f"按键 `{key or '-'}` 无对应跨端映射，已设为仅 Android 执行",
                    }
                )

        elif action == "wait":
            ms_val = _try_float(params.get("ms"))
            sec_val = _try_float(params.get("seconds"))
            if ms_val is not None:
                seconds = round(ms_val / 1000.0, 2)
                ios_params = {"seconds": max(0.1, seconds)}
                ios_override = {"seconds": ios_params["seconds"]}
                ready_count += 1
            elif sec_val is not None:
                ios_params = {"seconds": max(0.1, sec_val)}
                ios_override = {"seconds": ios_params["seconds"]}
                ready_count += 1
            elif params.get("seconds") is not None:
                raw_sec = params.get("seconds")
                ios_params = {"seconds": raw_sec}
                ios_override = {"seconds": raw_sec}
                warnings.append(f"步骤 {idx} [{name}] 等待时长含变量占位符，已保留待运行期解析")
                ready_count += 1
            elif params.get("ms") is not None:
                raw_ms = params.get("ms")
                ios_params = {"ms": raw_ms}
                ios_override = {"ms": raw_ms}
                warnings.append(f"步骤 {idx} [{name}] 毫秒等待时长含变量占位符，已保留待运行期解析")
                ready_count += 1
            else:
                ios_params = {"seconds": 1.0}
                ios_override = {"seconds": 1.0}
                ready_count += 1
            converted_count += 1

        elif action == "swipe":
            dur = _try_int(params.get("duration", 400)) or 400
            raw_x1 = params.get("x1") if params.get("x1") is not None else params.get("startX")
            raw_y1 = params.get("y1") if params.get("y1") is not None else params.get("startY")
            raw_x2 = params.get("x2") if params.get("x2") is not None else params.get("endX")
            raw_y2 = params.get("y2") if params.get("y2") is not None else params.get("endY")
            sx1, sy1, sx2, sy2 = _try_int(raw_x1), _try_int(raw_y1), _try_int(raw_x2), _try_int(raw_y2)
            if sx1 is not None and sy1 is not None and sx2 is not None and sy2 is not None:
                ios_params = {
                    "x": sx1,
                    "y": sy1,
                    "to_x": sx2,
                    "to_y": sy2,
                    "duration_ms": max(100, dur),
                }
            else:
                direction = str(params.get("direction") or "up").lower()
                defaults = {
                    "up": (200, 560, 200, 180),
                    "down": (200, 180, 200, 560),
                    "left": (320, 400, 60, 400),
                    "right": (60, 400, 320, 400),
                }
                x1, y1, x2, y2 = defaults.get(direction, (200, 560, 200, 180))
                ios_params = {"x": x1, "y": y1, "to_x": x2, "to_y": y2, "duration_ms": max(100, dur)}
            ios_override = dict(ios_params)
            ready_count += 1
            converted_count += 1

        elif action in {"assert_text", "click_image", "assert_image", "screenshot"}:
            ios_params = dict(params)
            ready_count += 1
            converted_count += 1

        else:
            unconvertible = True
            blockers.append(
                {
                    "step_index": idx,
                    "step_name": name,
                    "action": action,
                    "reason": f"动作 `{action}` 需确认 iOS Appium 兼容性，已设为仅 Android 执行",
                }
            )

        overrides = dict(step.get("platform_overrides") or {})
        if isinstance(manual, dict):
            ios_override.update({key: value for key, value in manual.items() if value is not None})
            ios_params.update({key: value for key, value in manual.items() if key != "_action" and value is not None})
        if ios_override:
            overrides["ios"] = ios_override
        step["platform_overrides"] = overrides
        if unconvertible:
            excluded_count += 1
            step["execute_on"] = ["android"]
        else:
            step["execute_on"] = step.get("execute_on") or ["android", "ios"]
            if "ios" in step["execute_on"]:
                step["ios_preview"] = {"action": ios_action, "name": name, "params": ios_params}
        converted_steps.append(step)

    ios_steps_payload = []
    for item in converted_steps:
        preview = item.get("ios_preview")
        if isinstance(preview, dict):
            for key in ("error_strategy", "retry_count", "on_error"):
                if key in item:
                    preview[key] = item[key]
            ios_steps_payload.append(preview)

    return {
        "cross_platform_steps": [{k: v for k, v in item.items() if k != "ios_preview"} for item in converted_steps],
        "ios_steps": ios_steps_payload,
        "summary": {
            "total": len(converted_steps),
            "ready_count": ready_count,
            "converted_count": converted_count,
            "excluded_count": excluded_count,
            "blocker_count": len(blockers),
        },
        "blockers": blockers,
        "warnings": warnings,
    }
