"""Export ATP Android low-code cases as standalone Auto.js / AutoX.js script bundles (.zip)."""

from __future__ import annotations

import base64
import binascii
import io
import json
import re
from typing import Any
import zipfile

_PACKAGE_RE = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")
_LINE_BREAK_RE = re.compile(r"[\r\n\u2028\u2029]+")
_DATA_IMAGE_RE = re.compile(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", re.DOTALL | re.IGNORECASE)
_SUPPORTED_PRESS_KEYS = frozenset({"BACK", "HOME", "RECENT"})

_AUTOJS_SUPPORTED_ACTIONS = frozenset(
    {
        "click",
        "long_click",
        "swipe",
        "input",
        "press_key",
        "start_app",
        "stop_app",
        "assert_text",
        "assert_element",
        "click_image",
        "wait",
        "screenshot",
    }
)


def _js_literal(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _extract_inline_image_asset(params: dict[str, Any], idx: int) -> tuple[str, bytes] | None:
    obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
    ext = "png"
    b64_payload = ""
    if obj_name.startswith("data:image/"):
        match = _DATA_IMAGE_RE.match(obj_name)
        if not match:
            return None
        subtype = match.group(1).lower()
        if subtype in {"jpeg", "jpg"}:
            ext = "jpg"
        elif subtype == "webp":
            ext = "webp"
        b64_payload = match.group(2)
    else:
        raw_b64 = params.get("template_base64")
        if isinstance(raw_b64, str) and raw_b64.strip():
            stripped = raw_b64.strip()
            match = _DATA_IMAGE_RE.match(stripped)
            if match:
                subtype = match.group(1).lower()
                if subtype in {"jpeg", "jpg"}:
                    ext = "jpg"
                elif subtype == "webp":
                    ext = "webp"
                b64_payload = match.group(2)
            else:
                b64_payload = stripped
    if not b64_payload:
        return None
    compact = re.sub(r"\s+", "", b64_payload)
    try:
        decoded = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        return None
    if not decoded:
        return None
    return f"inline_step_{idx}.{ext}", decoded


_RUNTIME_JS = r""""use strict";
const ATP_RUNTIME = {
  findNode(opts) {
    if (opts.resourceId) {
      const node = id(opts.resourceId).findOne(opts.timeoutMs || 5000);
      if (node) return node;
    }
    if (opts.text) {
      const node = text(opts.text).findOne(opts.timeoutMs || 5000);
      if (node) return node;
    }
    if (opts.contentDesc) {
      const node = desc(opts.contentDesc).findOne(opts.timeoutMs || 5000);
      if (node) return node;
    }
    return null;
  },
  clickStep(opts) {
    const node = this.findNode(opts);
    if (node) {
      if (node.clickable()) return node.click();
      const b = node.bounds();
      return click(b.centerX(), b.centerY());
    }
    if (opts.x != null && opts.y != null) return click(opts.x, opts.y);
    throw new Error("未找到点击目标: " + JSON.stringify(opts));
  },
  longClickStep(opts) {
    const dur = opts.duration || 800;
    const node = this.findNode(opts);
    if (node) {
      const b = node.bounds();
      return press(b.centerX(), b.centerY(), dur);
    }
    if (opts.x != null && opts.y != null) return press(opts.x, opts.y, dur);
    throw new Error("未找到长按目标");
  },
  inputStep(opts) {
    const target = {
      resourceId: opts.resourceId,
      text: opts.targetText,
      contentDesc: opts.contentDesc,
      timeoutMs: opts.timeoutMs || 5000
    };
    const node = (target.resourceId || target.text || target.contentDesc) ? this.findNode(target) : null;
    if (node) {
      node.setText(opts.text || "");
      return true;
    }
    setText(opts.text || "");
    return true;
  },
  swipeStep(opts) {
    const w = device.width || 1080;
    const h = device.height || 1920;
    const dur = opts.duration || 350;
    if (opts.x1 != null && opts.y1 != null && opts.x2 != null && opts.y2 != null) {
      const sx = opts.screenWidth ? (w / opts.screenWidth) : 1;
      const sy = opts.screenHeight ? (h / opts.screenHeight) : 1;
      return swipe(Math.round(opts.x1 * sx), Math.round(opts.y1 * sy), Math.round(opts.x2 * sx), Math.round(opts.y2 * sy), dur);
    }
    const dir = String(opts.direction || "up").toLowerCase();
    if (dir === "up") return swipe(w / 2, h * 0.8, w / 2, h * 0.2, dur);
    if (dir === "down") return swipe(w / 2, h * 0.2, w / 2, h * 0.8, dur);
    if (dir === "left") return swipe(w * 0.85, h / 2, w * 0.15, h / 2, dur);
    return swipe(w * 0.15, h / 2, w * 0.85, h / 2, dur);
  },
  pressKeyStep(key) {
    const upper = String(key || "BACK").toUpperCase();
    if (upper === "BACK") return back();
    if (upper === "HOME") return home();
    if (upper === "RECENT") return recents();
    throw new Error("不支持的物理按键: " + upper);
  },
  assertTextStep(expected) {
    const found = textContains(expected).findOne(5000) || descContains(expected).findOne(5000);
    if (!found) throw new Error("断言文本失败，未找到: " + expected);
    return true;
  },
  assertElementStep(resId) {
    const found = id(resId).findOne(5000);
    if (!found) throw new Error("断言元素失败，未找到: " + resId);
    return true;
  },
  _captureGranted: false,
  ensureCapture() {
    if (this._captureGranted) return true;
    this._captureGranted = !!requestScreenCapture();
    if (!this._captureGranted) throw new Error("未授予截屏权限");
    return true;
  },
  clickImageStep(assetPath) {
    this.ensureCapture();
    const tpl = images.read(assetPath);
    if (!tpl) throw new Error("模板图读取失败: " + assetPath);
    try {
      const cap = captureScreen();
      const pt = images.findImage(cap, tpl, { threshold: 0.8 });
      if (!pt) throw new Error("未匹配到模板图像: " + assetPath);
      click(pt.x + tpl.getWidth() / 2, pt.y + tpl.getHeight() / 2);
      return true;
    } finally {
      tpl.recycle();
    }
  }
};
module.exports = ATP_RUNTIME;
"""


def precheck_autojs_export(
    steps: list[dict[str, Any]],
    *,
    missing_assets: set[str] | None = None,
) -> dict[str, Any]:
    """Validate whether Android steps can be compiled cleanly for Auto.js / AutoX.js."""
    issues: list[dict[str, Any]] = []
    missing_set = missing_assets or set()
    for idx, step in enumerate(steps or [], start=1):
        if not isinstance(step, dict):
            issues.append(
                {
                    "step_index": idx,
                    "step_name": f"Step {idx}",
                    "action": "",
                    "severity": "warning",
                    "message": "步骤结构无效（非字典对象），导出脚本将跳过该步",
                }
            )
            continue
        action = str(step.get("action") or "").strip().lower()
        name = str(step.get("name") or f"Step {idx}")
        raw_params = step.get("params")
        params = raw_params if isinstance(raw_params, dict) else {}
        if action not in _AUTOJS_SUPPORTED_ACTIONS:
            issues.append(
                {
                    "step_index": idx,
                    "step_name": name,
                    "action": action,
                    "severity": "warning",
                    "message": f"Auto.js 离线 runtime 暂不支持动作 `{action}`，导出脚本将跳过该步",
                }
            )
            continue
        has_coords = params.get("x") is not None and params.get("y") is not None
        if action in {"click", "long_click"} and not (
            has_coords
            or any(
                params.get(k) not in (None, "")
                for k in ("text", "resourceId", "resource_id", "contentDesc", "content_desc")
            )
        ):
            issues.append(
                {
                    "step_index": idx,
                    "step_name": name,
                    "action": action,
                    "severity": "error",
                    "message": "缺少点击定位属性或完整坐标 (x, y)",
                }
            )
        if action == "press_key":
            upper_key = str(params.get("key") or "BACK").strip().upper()
            if upper_key not in _SUPPORTED_PRESS_KEYS:
                issues.append(
                    {
                        "step_index": idx,
                        "step_name": name,
                        "action": action,
                        "severity": "warning",
                        "message": f"Auto.js 离线 runtime 仅支持 BACK / HOME / RECENT 按键，不支持 `{upper_key}`",
                    }
                )
        if action in {"start_app", "stop_app"}:
            pkg = str(params.get("package") or "").strip()
            if not pkg:
                issues.append(
                    {
                        "step_index": idx,
                        "step_name": name,
                        "action": action,
                        "severity": "error",
                        "message": "缺少应用包名 package",
                    }
                )
            elif not _PACKAGE_RE.match(pkg):
                issues.append(
                    {
                        "step_index": idx,
                        "step_name": name,
                        "action": action,
                        "severity": "error",
                        "message": f"包名格式非法: {pkg}",
                    }
                )
        if action == "click_image":
            obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
            has_inline = bool(obj_name.startswith("data:image/") or str(params.get("template_base64") or "").strip())
            if has_inline:
                if _extract_inline_image_asset(params, idx) is None:
                    issues.append(
                        {
                            "step_index": idx,
                            "step_name": name,
                            "action": action,
                            "severity": "error",
                            "message": "视觉模板 Base64 图像数据无效",
                        }
                    )
            elif not obj_name or obj_name in missing_set:
                issues.append(
                    {
                        "step_index": idx,
                        "step_name": name,
                        "action": action,
                        "severity": "error",
                        "message": f"缺少视觉模板文件: {obj_name or '未指定'}",
                    }
                )
    ok = not any(item["severity"] == "error" for item in issues)
    return {"ok": ok, "issues": issues}


def build_autojs_zip_bytes(
    *,
    case_id: int,
    case_code: str,
    case_name: str,
    steps: list[dict[str, Any]],
    assets: dict[str, bytes] | None = None,
    missing_assets: set[str] | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Compile Android low-code steps into a runnable Auto.js project ZIP archive."""
    precheck = precheck_autojs_export(steps, missing_assets=missing_assets)
    asset_map = dict(assets or {})
    archive_assets: dict[str, bytes] = {}
    asset_rel_paths: dict[str, str] = {}
    used_filenames: set[str] = set()

    def _register_asset(key: str, preferred_name: str, raw_bytes: bytes, step_idx: int | None = None) -> str:
        existing = asset_rel_paths.get(key)
        if existing is not None:
            return existing
        base_name = preferred_name.split("/")[-1].strip() or "template.png"
        candidate = base_name
        if candidate in used_filenames:
            prefix = f"step_{step_idx}_" if step_idx is not None else "asset_"
            candidate = f"{prefix}{base_name}"
        counter = 1
        while candidate in used_filenames:
            counter += 1
            candidate = f"{counter}_{base_name}"
        used_filenames.add(candidate)
        rel_path = f"assets/{candidate}"
        asset_rel_paths[key] = rel_path
        archive_assets[rel_path] = raw_bytes
        return rel_path

    safe_banner = _js_literal(f"开始执行 ATP 离线导出用例: {case_code} ({case_name})")
    lines: list[str] = [
        'const runtime = require("./runtime.js");',
        f"console.log({safe_banner});",
        "",
    ]

    for idx, step in enumerate(steps or [], start=1):
        if not isinstance(step, dict):
            continue
        action = str(step.get("action") or "").strip().lower()
        name = _LINE_BREAK_RE.sub(" ", str(step.get("name") or f"step_{idx}")).strip()
        raw_params = step.get("params")
        params = dict(raw_params) if isinstance(raw_params, dict) else {}
        lines.append(f"// Step {idx}: {name}")
        if action == "start_app":
            raw_pkg = str(params.get("package") or "").strip()
            if _PACKAGE_RE.match(raw_pkg):
                pkg = _js_literal(raw_pkg)
                lines.append(f"app.launchPackage({pkg}); sleep(1500);")
            else:
                lines.append(f"toastLog({_js_literal(f'跳过非法包名 start_app: {raw_pkg}')});")
        elif action == "stop_app":
            raw_pkg = str(params.get("package") or "").strip()
            if _PACKAGE_RE.match(raw_pkg):
                pkg = _js_literal(raw_pkg)
                lines.append(f"shell('am force-stop ' + {pkg}, false);")
            else:
                lines.append(f"toastLog({_js_literal(f'跳过非法包名 stop_app: {raw_pkg}')});")
        elif action == "click":
            opts = _js_literal(
                {
                    "text": params.get("text") or "",
                    "resourceId": params.get("resourceId") or params.get("resource_id") or "",
                    "contentDesc": params.get("contentDesc") or params.get("content_desc") or "",
                    "x": params.get("x"),
                    "y": params.get("y"),
                }
            )
            lines.append(f"runtime.clickStep({opts});")
        elif action == "long_click":
            opts = _js_literal(
                {
                    "text": params.get("text") or "",
                    "resourceId": params.get("resourceId") or params.get("resource_id") or "",
                    "contentDesc": params.get("contentDesc") or params.get("content_desc") or "",
                    "x": params.get("x"),
                    "y": params.get("y"),
                    "duration": params.get("duration", 800),
                }
            )
            lines.append(f"runtime.longClickStep({opts});")
        elif action == "input":
            opts = _js_literal(
                {
                    "text": params.get("text", params.get("value", "")),
                    "targetText": params.get("targetText") or params.get("target_text") or "",
                    "resourceId": params.get("resourceId") or params.get("resource_id") or "",
                    "contentDesc": params.get("contentDesc") or params.get("content_desc") or "",
                }
            )
            lines.append(f"runtime.inputStep({opts});")
        elif action == "swipe":
            lines.append(f"runtime.swipeStep({_js_literal(params)});")
        elif action == "press_key":
            lines.append(f"runtime.pressKeyStep({_js_literal(params.get('key', 'BACK'))});")
        elif action == "assert_text":
            lines.append(f"runtime.assertTextStep({_js_literal(str(params.get('text') or ''))});")
        elif action == "assert_element":
            res_id = str(params.get("resourceId") or params.get("resource_id") or "")
            lines.append(f"runtime.assertElementStep({_js_literal(res_id)});")
        elif action == "click_image":
            inline_asset = _extract_inline_image_asset(params, idx)
            obj_name = str(params.get("image_object_name") or params.get("image_path") or "").strip()
            if inline_asset is not None:
                inline_name, inline_bytes = inline_asset
                local_asset = _register_asset(f"__inline__{idx}", inline_name, inline_bytes, step_idx=idx)
            elif obj_name in asset_map:
                local_asset = _register_asset(obj_name, obj_name, asset_map[obj_name], step_idx=idx)
            else:
                local_asset = obj_name
            lines.append(f"runtime.clickImageStep({_js_literal(local_asset)});")
        elif action == "wait":
            try:
                wait_ms = max(100, min(int(params.get("ms", 1000)), 60000))
            except (TypeError, ValueError):
                wait_ms = 1000
            lines.append(f"sleep({wait_ms});")
        elif action == "screenshot":
            lines.append("toastLog('截图保留步骤');")
        else:
            skip_msg = _js_literal(f"跳过离线暂不支持步骤: {action}")
            lines.append(f"toastLog({skip_msg});")
        lines.append("")

    for obj_name, raw_bytes in asset_map.items():
        if obj_name not in asset_rel_paths:
            _register_asset(obj_name, obj_name, raw_bytes)

    lines.append("console.log('用例执行完成');")
    main_js = "\n".join(lines)
    manifest = {
        "schema": "atp-autojs-bundle-v1",
        "case_id": case_id,
        "case_code": case_code,
        "case_name": case_name,
        "main": "main.js",
        "step_count": len(steps or []),
        "precheck": precheck,
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
        zf.writestr("runtime.js", _RUNTIME_JS)
        zf.writestr("main.js", main_js)
        for rel_path, raw_bytes in archive_assets.items():
            zf.writestr(rel_path, raw_bytes)
    return buf.getvalue(), manifest
