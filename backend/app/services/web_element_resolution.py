"""Project-scoped locator expansion shared by desktop dispatch and browser workers."""

from typing import Any

from app.models.web_assets import WebElementAsset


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
    if strategy in {"text", "label", "placeholder", "role"}:
        selector = f"{strategy}={value}"
        name = str(locator.get("name", "")).strip()
        if strategy == "role" and name:
            selector += f'[name="{name.replace(chr(34), chr(92) + chr(34))}"]'
        return selector
    if strategy in {"test_id", "testid"}:
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'[data-testid="{escaped}"]'
    return ""


def asset_selectors(asset: WebElementAsset) -> list[str]:
    if not isinstance(asset.locator, dict) or not isinstance(asset.fallback_locators or [], list):
        return []
    selectors = [locator_to_selector(asset.locator)]
    selectors.extend(locator_to_selector(item) for item in (asset.fallback_locators or []) if isinstance(item, dict))
    return list(dict.fromkeys(selector for selector in selectors if selector))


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
    selectors = asset_selectors(asset)
    if not selectors:
        raise ValueError("元素资产没有可用定位器")
    return {
        **params,
        "selector": selectors[0],
        "_asset_selectors": selectors,
        "element_asset_version": getattr(asset, "version", None) or 1,
    }
