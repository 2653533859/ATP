"""Cross-platform ADB device mirror, input control, and UI hierarchy inspection helpers."""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
from typing import Any

from atp_device_engine.adb_driver import AdbDriver, sanitize_adb_input_text

_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
_ANCHOR_NOISE_RE = re.compile(r"^(?:\d{1,2}:\d{2}(?::\d{2})?|\d+(?:\.\d+)?%|\d+\+?|[\W_]+)$")
_DYNAMIC_TIME_RANGE_RE = re.compile(
    r"^(?:\[\s*)?\d{1,2}:\d{2}(?::\d{2})?\s*[,/\-]\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*\])?$"
)
_SYSTEM_ANCHOR_PACKAGES = frozenset({"com.android.systemui"})
_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")
_FOCUS_COMPONENT_RE = re.compile(
    r"(?:mCurrentFocus|mFocusedApp|topResumedActivity|mResumedActivity)"
    r"=[^\r\n]*?\s+([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+)/([^\s\}]+)"
)


def encode_screenshot(data: bytes, max_width: int | None = None, fmt: str = "png") -> tuple[bytes, str]:
    """Optionally resize and transcode raw PNG screencap bytes into PNG or JPEG."""
    normalized_fmt = "jpeg" if fmt == "jpeg" else "png"
    if not max_width and normalized_fmt == "png":
        return data, "image/png"
    try:
        from PIL import Image
    except ImportError:
        return data, "image/png"

    try:
        image: Image.Image = Image.open(io.BytesIO(data))
    except Exception:
        return data, "image/png"

    if max_width and image.width > max_width:
        height = max(1, round(image.height * (max_width / image.width)))
        image = image.resize((max_width, height), Image.Resampling.BILINEAR)
    buffer = io.BytesIO()
    if normalized_fmt == "jpeg":
        image.convert("RGB").save(buffer, format="JPEG", quality=75)
        return buffer.getvalue(), "image/jpeg"
    image.save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue(), "image/png"


def capture_screenshot(
    driver: AdbDriver,
    serial: str,
    *,
    max_width: int | None = None,
    fmt: str = "png",
    timeout: int = 10,
) -> tuple[bytes, str] | None:
    """Capture a single PNG/JPEG frame directly from a local ADB device."""
    raw = driver.run_bytes("-s", serial, "exec-out", "screencap", "-p", timeout=timeout)
    if not raw:
        return None
    return encode_screenshot(raw, max_width=max_width, fmt=fmt)


def send_tap(driver: AdbDriver, serial: str, x: int, y: int, *, timeout: int = 10) -> bool:
    return driver.run("-s", serial, "shell", "input", "tap", str(int(x)), str(int(y)), timeout=timeout) is not None


def send_swipe(
    driver: AdbDriver,
    serial: str,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    *,
    duration_ms: int = 300,
    timeout: int = 10,
) -> bool:
    clamped = max(100, min(int(duration_ms), 5000))
    return (
        driver.run(
            "-s",
            serial,
            "shell",
            "input",
            "swipe",
            str(int(x1)),
            str(int(y1)),
            str(int(x2)),
            str(int(y2)),
            str(clamped),
            timeout=timeout,
        )
        is not None
    )


def send_keyevent(driver: AdbDriver, serial: str, keycode: str | int, *, timeout: int = 10) -> bool:
    return driver.run("-s", serial, "shell", "input", "keyevent", str(keycode).strip(), timeout=timeout) is not None


def send_text(driver: AdbDriver, serial: str, text: str, *, timeout: int = 10) -> bool:
    safe_text = sanitize_adb_input_text(text)
    if not safe_text:
        return False
    return driver.run("-s", serial, "shell", "input", "text", safe_text, timeout=timeout) is not None


def extract_hierarchy_xml(output: str) -> str | None:
    """Extract `<hierarchy>...</hierarchy>` payload from mixed uiautomator output."""
    start = output.find("<hierarchy")
    if start < 0:
        return None
    end_marker = "</hierarchy>"
    end = output.find(end_marker, start)
    if end < 0:
        return None
    return output[start : end + len(end_marker)]


def parse_bounds(value: str | None) -> tuple[int, int, int, int] | None:
    if not value:
        return None
    match = _BOUNDS_RE.fullmatch(value.strip())
    if not match:
        return None
    left, top, right, bottom = (int(item) for item in match.groups())
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def _is_unstable_locator_text(value: str) -> bool:
    stripped = " ".join((value or "").split())
    if not stripped:
        return False
    return bool(_DYNAMIC_TIME_RANGE_RE.fullmatch(stripped) or _ANCHOR_NOISE_RE.fullmatch(stripped))


def _is_noisy_anchor_text(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < 2 or len(stripped) > 40 or "\n" in stripped or "\r" in stripped:
        return True
    return bool(_ANCHOR_NOISE_RE.fullmatch(stripped))


def parse_ui_target(output: str, x: int, y: int) -> dict[str, Any] | None:
    """Return best UI locator node matching coordinates (x, y)."""
    hierarchy_xml = extract_hierarchy_xml(output)
    if not hierarchy_xml:
        return None
    try:
        root = ET.fromstring(hierarchy_xml)
    except ET.ParseError:
        return None

    candidates: list[tuple[tuple[int, int, int, int], dict[str, Any]]] = []
    for node in root.iter("node"):
        bounds = parse_bounds(node.attrib.get("bounds"))
        if not bounds:
            continue
        left, top, right, bottom = bounds
        if not (left <= x <= right and top <= y <= bottom):
            continue
        if node.attrib.get("visible-to-user") == "false":
            continue
        raw_text = node.attrib.get("text", "").strip()
        text = "" if _is_unstable_locator_text(raw_text) else raw_text
        resource_id = node.attrib.get("resource-id", "").strip()
        raw_desc = node.attrib.get("content-desc", "").strip()
        content_desc = "" if _is_unstable_locator_text(raw_desc) else raw_desc
        clickable = node.attrib.get("clickable") == "true"
        enabled = node.attrib.get("enabled", "true") != "false"
        meaningful = bool(text or resource_id or content_desc)
        area = (right - left) * (bottom - top)
        target = {
            "text": text or None,
            "resourceId": resource_id or None,
            "contentDesc": content_desc or None,
            "className": node.attrib.get("class", "").strip() or None,
            "bounds": {"left": left, "top": top, "right": right, "bottom": bottom},
            "clickable": clickable,
            "enabled": enabled,
        }
        rank = (int(clickable and meaningful), int(meaningful), int(clickable), -area)
        candidates.append((rank, target))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    best = candidates[0][1]
    if not any(best.get(k) for k in ("text", "resourceId", "contentDesc")):
        return None
    return best


def parse_ui_target_fallback_bounds(output: str, x: int, y: int) -> dict[str, int] | None:
    """Return smallest matching non-empty bounds when semantic attributes are absent."""
    hierarchy_xml = extract_hierarchy_xml(output)
    if not hierarchy_xml:
        return None
    try:
        root = ET.fromstring(hierarchy_xml)
    except ET.ParseError:
        return None

    best: tuple[int, dict[str, int]] | None = None
    for node in root.iter("node"):
        if node.attrib.get("visible-to-user") == "false":
            continue
        bounds = parse_bounds(node.attrib.get("bounds"))
        if not bounds:
            continue
        left, top, right, bottom = bounds
        if not (left <= x <= right and top <= y <= bottom):
            continue
        area = (right - left) * (bottom - top)
        if area <= 0:
            continue
        if best is None or area < best[0]:
            best = (area, {"left": left, "top": top, "right": right, "bottom": bottom})
    return best[1] if best is not None else None


def parse_ui_hierarchy_nodes(output: str, *, limit: int = 500) -> list[dict[str, Any]]:
    """Parse visible UI hierarchy nodes for hover highlight overlay."""
    hierarchy_xml = extract_hierarchy_xml(output)
    if not hierarchy_xml:
        return []
    try:
        root = ET.fromstring(hierarchy_xml)
    except ET.ParseError:
        return []

    nodes: list[dict[str, Any]] = []
    for node in root.iter("node"):
        if node.attrib.get("visible-to-user") == "false":
            continue
        bounds = parse_bounds(node.attrib.get("bounds"))
        if not bounds:
            continue
        left, top, right, bottom = bounds
        raw_text = node.attrib.get("text", "").strip()
        raw_desc = node.attrib.get("content-desc", "").strip()
        nodes.append(
            {
                "bounds": {"left": left, "top": top, "right": right, "bottom": bottom},
                "area": (right - left) * (bottom - top),
                "text": "" if _is_unstable_locator_text(raw_text) else raw_text,
                "resourceId": node.attrib.get("resource-id", "").strip(),
                "contentDesc": "" if _is_unstable_locator_text(raw_desc) else raw_desc,
                "className": node.attrib.get("class", "").strip(),
                "packageName": node.attrib.get("package", "").strip(),
                "clickable": node.attrib.get("clickable") == "true",
                "enabled": node.attrib.get("enabled", "true") != "false",
                "isLeaf": len(node) == 0,
            }
        )
        if len(nodes) >= limit:
            break
    return nodes


def parse_ui_anchors(output: str) -> dict[str, Any] | None:
    """Extract stable UI assertion anchors from a UIAutomator XML dump."""
    hierarchy_xml = extract_hierarchy_xml(output)
    if not hierarchy_xml:
        return None
    try:
        root = ET.fromstring(hierarchy_xml)
    except ET.ParseError:
        return None

    text_candidates: list[tuple[tuple[int, ...], str]] = []
    resource_candidates: list[tuple[tuple[int, ...], str]] = []
    desc_candidates: list[tuple[tuple[int, ...], str]] = []
    package_counts: dict[str, int] = {}

    for node in root.iter("node"):
        if node.attrib.get("visible-to-user") == "false":
            continue
        bounds = parse_bounds(node.attrib.get("bounds"))
        if not bounds:
            continue
        pkg = node.attrib.get("package", "").strip()
        if pkg in _SYSTEM_ANCHOR_PACKAGES:
            continue
        if pkg:
            package_counts[pkg] = package_counts.get(pkg, 0) + 1

        left, top, _right, _bottom = bounds
        class_name = node.attrib.get("class", "").strip()
        is_edit = "EditText" in class_name
        clickable = node.attrib.get("clickable") == "true"
        enabled = node.attrib.get("enabled", "true") != "false"

        text = " ".join(node.attrib.get("text", "").split())
        if text and not is_edit and not _is_noisy_anchor_text(text):
            text_candidates.append(((int(enabled), int(not clickable), int(len(text) <= 20), -top, -left), text))

        resource_id = node.attrib.get("resource-id", "").strip()
        if (
            resource_id
            and ":id/" in resource_id
            and not resource_id.startswith(("android:id/", "com.android.systemui:id/"))
        ):
            has_label = bool(text or node.attrib.get("content-desc", "").strip())
            resource_candidates.append(
                ((int(enabled), int(not is_edit), int(has_label), int(clickable), -top, -left), resource_id)
            )

        content_desc = " ".join(node.attrib.get("content-desc", "").split())
        if content_desc and not _is_noisy_anchor_text(content_desc):
            desc_candidates.append(
                ((int(enabled), int(clickable), int(len(content_desc) <= 20), -top, -left), content_desc)
            )

    best_text = max(text_candidates, key=lambda item: item[0])[1] if text_candidates else None
    best_resource_id = max(resource_candidates, key=lambda item: item[0])[1] if resource_candidates else None
    best_content_desc = max(desc_candidates, key=lambda item: item[0])[1] if desc_candidates else None
    dominant_package = max(package_counts.items(), key=lambda item: item[1])[0] if package_counts else None

    if not any((best_text, best_resource_id, best_content_desc)):
        return None
    return {
        "text": best_text,
        "resourceId": best_resource_id,
        "contentDesc": best_content_desc,
        "packageName": dominant_package,
    }


def dump_ui_hierarchy_xml(
    driver: AdbDriver,
    serial: str,
    *,
    timeout: int = 10,
) -> tuple[str | None, dict[str, str | None]]:
    """Dump UIAutomator hierarchy XML on the local device."""
    hierarchy_path = "/sdcard/atp-ui-hierarchy.xml"
    dump_out = driver.run("-s", serial, "shell", "uiautomator", "dump", hierarchy_path, timeout=timeout)
    if dump_out is None:
        return None, {"status": "unavailable", "code": "uiautomator_dump_failed"}
    cat_out = driver.run("-s", serial, "shell", "cat", hierarchy_path, timeout=timeout)
    if cat_out is None:
        return None, {"status": "unavailable", "code": "uiautomator_read_failed"}
    return cat_out, {"status": "found", "code": None}


def inspect_ui_target(
    driver: AdbDriver,
    serial: str,
    x: int,
    y: int,
    *,
    include_fallback_bounds: bool = False,
    timeout: int = 10,
) -> dict[str, Any]:
    xml_out, diagnostic = dump_ui_hierarchy_xml(driver, serial, timeout=timeout)
    if xml_out is None:
        return {"target": None, "diagnostic": diagnostic}
    target = parse_ui_target(xml_out, x, y)
    payload: dict[str, Any] = {
        "target": target,
        "diagnostic": {"status": "found" if target else "not_found", "code": None if target else "target_not_found"},
    }
    if include_fallback_bounds and target is None:
        bounds = parse_ui_target_fallback_bounds(xml_out, x, y)
        if bounds is not None:
            payload["fallback_bounds"] = bounds
    return payload


def inspect_ui_anchors(driver: AdbDriver, serial: str, *, timeout: int = 10) -> dict[str, Any]:
    xml_out, diagnostic = dump_ui_hierarchy_xml(driver, serial, timeout=timeout)
    if xml_out is None:
        return {"anchors": None, "diagnostic": diagnostic}
    anchors = parse_ui_anchors(xml_out)
    return {
        "anchors": anchors,
        "diagnostic": {"status": "found" if anchors else "not_found", "code": None if anchors else "anchor_not_found"},
    }


def inspect_ui_hierarchy(driver: AdbDriver, serial: str, *, timeout: int = 10) -> dict[str, Any]:
    xml_out, diagnostic = dump_ui_hierarchy_xml(driver, serial, timeout=timeout)
    if xml_out is None:
        return {"nodes": [], "diagnostic": diagnostic}
    nodes = parse_ui_hierarchy_nodes(xml_out)
    return {
        "nodes": nodes,
        "diagnostic": {"status": "found" if nodes else "not_found", "code": None if nodes else "hierarchy_empty"},
    }


def list_packages(
    driver: AdbDriver, serial: str, *, include_system: bool = False, timeout: int = 10
) -> dict[str, Any] | None:
    """List installed Android packages and active foreground package/activity on local device."""
    pm_args = ["-s", serial, "shell", "pm", "list", "packages"]
    if not include_system:
        pm_args.append("-3")
    pm_out = driver.run(*pm_args, timeout=timeout)
    if pm_out is None:
        return None
    packages: set[str] = set()
    for raw_line in pm_out.splitlines():
        line = raw_line.strip()
        if not line.startswith("package:"):
            continue
        candidate = line[len("package:") :].strip()
        if "=" in candidate:
            candidate = candidate.rsplit("=", 1)[-1].strip()
        if _PACKAGE_RE.fullmatch(candidate):
            packages.add(candidate)
    sorted_packages = sorted(packages)

    current_package: str | None = None
    current_activity: str | None = None
    for dump_args in (
        ("-s", serial, "shell", "dumpsys", "window", "displays"),
        ("-s", serial, "shell", "dumpsys", "activity", "activities"),
    ):
        dump_out = driver.run(*dump_args, timeout=5)
        if not dump_out:
            continue
        match = _FOCUS_COMPONENT_RE.search(dump_out)
        if match:
            pkg = match.group(1).strip()
            act = match.group(2).strip().rstrip("}")
            if _PACKAGE_RE.fullmatch(pkg):
                current_package = pkg
                current_activity = act or None
                break

    if current_package:
        sorted_packages = [current_package, *[pkg for pkg in sorted_packages if pkg != current_package]]

    return {
        "current_package": current_package,
        "current_activity": current_activity,
        "packages": sorted_packages,
    }
