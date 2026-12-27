"""Project-scoped locator expansion shared by desktop dispatch and browser workers."""

from typing import Any

from app.models.web_assets import WebElementAsset


def _xpath_literal(value: str) -> str:
    if "'" not in value:
        return f"'{value}'"
    return "concat(" + ', "\'", '.join(f"'{part}'" for part in value.split("'")) + ")"


def locator_to_selector(locator: dict[str, Any]) -> str:
    """Convert a stored element locator into a Playwright selector string."""
    strategy = str(locator.get("strategy", "css")).strip().lower()
    raw = locator.get("value")
    value = raw.strip() if isinstance(raw, str) else ""
    if not value:
        return ""
    if strategy in {"css", "locator"}:
        return value
    if strategy == "xpath":
        return f"xpath={value}"
    # 兼容只接收字符串的旧版执行端。新版按下方保留的语义调用原生 Locator。
    if strategy == "placeholder":
        return f"xpath=//*[@placeholder={_xpath_literal(value)}]"
    if strategy == "label":
        literal = _xpath_literal(value)
        labels = f"//label[normalize-space(.)={literal}]"
        return (
            f"xpath=//*[@aria-label={literal} or @id={labels}/@for "
            f"or @aria-labelledby=//*[normalize-space(.)={literal}]/@id] "
            f"| {labels}//*[self::input or self::select or self::textarea or self::button]"
        )
    if strategy in {"text", "role"}:
        selector = f"{strategy}={value}"
        name = str(locator.get("name", "")).strip()
        if strategy == "role" and name:
            escaped = name.replace("\\", "\\\\").replace('"', '\\"')
            selector += f'[name="{escaped}"]'
        return selector
    if strategy in {"test_id", "testid"}:
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'[data-testid="{escaped}"]'
    return ""


def _ordered_locators(asset: WebElementAsset) -> dict[str, dict[str, str]]:
    if not isinstance(asset.locator, dict) or not isinstance(asset.fallback_locators or [], list):
        return {}
    ordered: dict[str, dict[str, str]] = {}
    for locator in [asset.locator, *(asset.fallback_locators or [])]:
        if isinstance(locator, dict) and (selector := locator_to_selector(locator)):
            ordered.setdefault(
                selector,
                {
                    "strategy": str(locator.get("strategy", "css")).strip().lower(),
                    "value": locator["value"].strip(),
                    "name": str(locator.get("name") or "").strip(),
                },
            )
    return ordered


def asset_selectors(asset: WebElementAsset) -> list[str]:
    return list(_ordered_locators(asset))


def parse_web_asset_id(raw: Any) -> int:
    if (
        isinstance(raw, bool)
        or not isinstance(raw, (int, str))
        or not str(raw).isascii()
        or not str(raw).isdigit()
        or int(raw) <= 0
    ):
        raise ValueError("元素资产 ID 无效")
    return int(raw)


def bind_web_element(params: dict[str, Any], asset: WebElementAsset) -> dict[str, Any]:
    """资产一经绑定，主定位和备用列表都来自当前项目的资产，不能沿用用例中的旧值。"""
    ordered = _ordered_locators(asset)
    selectors = list(ordered)
    if not selectors:
        raise ValueError("元素资产没有可用定位器")
    return {
        **params,
        "selector": selectors[0],
        "_asset_selectors": selectors,
        "_asset_locators": list(ordered.values()),
        "element_asset_version": getattr(asset, "version", None) or 1,
    }
