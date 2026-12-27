"""只匹配界面树的可见节点。独立桌面引擎通过同一组界面样本校验。"""

from collections.abc import Iterator
from typing import Any
from xml.etree.ElementTree import Element, ParseError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException


def _visible_attributes(source: str, android: bool) -> Iterator[dict[str, str]]:
    if android:
        # adb shell 会在 XML 前后附加诊断输出。
        start = source.find("<hierarchy")
        end = source.find("</hierarchy>", start)
        if start >= 0 and end >= start:
            source = source[start : end + len("</hierarchy>")]
    root: Element = ElementTree.fromstring(source, forbid_dtd=True)
    if android and root.tag != "hierarchy":
        raise ValueError("无效的 Android 层级")
    pending = [root]
    while pending:
        node = pending.pop()
        attrs = node.attrib
        if any(attrs.get(key, "").lower() in {"false", "0"} for key in ("visible", "visible-to-user", "displayed")):
            continue
        if not android or node.tag == "node":
            if (
                not android
                and node.tag.endswith("StaticText")
                and not any(attrs.get(field) for field in ("text", "value", "label"))
            ):
                attrs = {**attrs, "text": attrs.get("name", "")}
            yield attrs
        pending.extend(node)


def _matches_element(attrs: dict[str, str], selectors: dict[str, str], android: bool) -> bool:
    for key, value in selectors.items():
        if not android and key == "text":
            if not any(attrs.get(k, "").strip() == value for k in ("label", "value", "text")):
                return False
        elif attrs.get(key, "").strip() != value:
            return False
    return True


def assert_mobile_source(source: str, action: str, params: dict[str, Any], *, android: bool) -> dict[str, Any]:
    expect = str(params.get("expect") or "present").strip().lower()
    if expect not in {"present", "absent"}:
        return {"success": False, "error": "expect 必须为 present 或 absent"}
    try:
        nodes = list(_visible_attributes(source, android))
    except (ParseError, DefusedXmlException, ValueError, LookupError):
        return {"success": False, "error": "无法解析当前界面层级 XML"}

    if action == "assert_text":
        expected = params.get("text") or params.get("expected")
        if not isinstance(expected, str) or not expected.strip():
            return {"success": False, "error": "文本断言缺少预期文本"}
        fields = ("text", "content-desc") if android else ("label", "value", "text")
        found = any(expected in node.get(key, "") for node in nodes for key in fields)
        ok = not found if expect == "absent" else found
        if not android:
            return {"success": ok, "expected": expected, "source_contains": found}
        if ok:
            return {"success": True}
        return {"success": False, "error": f"页面中{'仍存在' if found else '未找到'}文本: {expected}"}

    locator = (
        {
            "resource-id": params.get("resourceId") or params.get("resource_id"),
            "text": params.get("text"),
            "content-desc": params.get("contentDesc") or params.get("content_desc"),
            "class": params.get("className") or params.get("class_name"),
        }
        if android
        else {
            "name": params.get("name")
            or params.get("resourceId")
            or params.get("resource_id")
            or params.get("accessibility_id")
            or params.get("value"),
            "label": params.get("label"),
            "text": params.get("text"),
        }
    )
    selectors = {key: str(value).strip() for key, value in locator.items() if value and str(value).strip()}
    if not selectors:
        return {"success": False, "error": "元素断言缺少定位条件"}
    count = sum(_matches_element(node, selectors, android) for node in nodes)
    return assert_visible_count(count, params, next(iter(selectors.values())))


def assert_visible_count(count: int, params: dict[str, Any], name: str) -> dict[str, Any]:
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
    if count == 0 and expect == "present":
        return {"success": False, "error": f"未找到元素: {name}"}
    return {"success": False, "error": f"元素匹配数量不符合预期，实际 {count} 个"}
