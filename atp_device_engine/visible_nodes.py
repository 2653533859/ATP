"""Node-level assertions shared by the USB Android and iOS runners."""

import xml.etree.ElementTree as ET
from collections.abc import Iterator
from typing import Any


def visible_nodes(root: ET.Element) -> Iterator[ET.Element]:
    pending = [root]
    while pending:
        node = pending.pop()
        if any(node.get(key, "").lower() in {"false", "0"} for key in ("visible", "visible-to-user", "displayed")):
            continue
        yield node
        pending.extend(reversed(node))


def assert_text(root: ET.Element, params: dict[str, Any], *, ios: bool = False) -> dict[str, Any]:
    text = params.get("text") or params.get("expected")
    if not isinstance(text, str) or not text.strip():
        return {"success": False, "error": "文本断言缺少预期文本"}
    expect = str(params.get("expect") or "present").strip().lower()
    if expect not in {"present", "absent"}:
        return {"success": False, "error": "expect 必须为 present 或 absent"}
    fields = ("label", "value", "text") if ios else ("text", "content-desc")
    found = False
    for node in visible_nodes(root):
        if not ios and node.tag != "node":
            continue
        values = [node.get(key, "") for key in fields]
        if ios and not any(values) and node.tag.endswith("StaticText"):
            values.append(node.get("name", ""))
        if any(text in value for value in values):
            found = True
            break
    if found == (expect == "present"):
        return {"success": True}
    return {"success": False, "error": f"页面中{'仍存在' if found else '未找到'}文本: {text}"}


def assert_count(count: int, params: dict[str, Any]) -> dict[str, Any]:
    expect = str(params.get("expect") or "present").strip().lower()
    if expect not in {"present", "absent"}:
        return {"success": False, "error": "expect 必须为 present 或 absent"}
    exact, minimum = params.get("count"), params.get("min_count")
    if any(value is not None and (type(value) is not int or value < 0) for value in (exact, minimum)):
        return {"success": False, "error": "元素数量必须是非负整数"}
    if expect == "absent":
        ok = count == 0
    else:
        ok = count == exact if exact is not None else count >= max(1, minimum or 1)
    if ok:
        return {"success": True, "data": {"matched_count": count}}
    return {"success": False, "error": f"元素匹配数量不符合预期，实际 {count} 个"}
