"""同一套定位语义供同步桌面、异步 Worker 和录制试跑使用。"""

from __future__ import annotations

# 两端分别打包。修改时请同步 backend/app/services 和 atp_device_engine 下的同名文件。

from typing import Any, Literal


def _semantic_locator(page: Any, params: dict[str, Any], selector: str) -> Any:
    selectors, locators = params.get("_asset_selectors"), params.get("_asset_locators")
    if isinstance(selectors, list) and isinstance(locators, list) and selector in selectors:
        index = selectors.index(selector)
        locator = locators[index] if index < len(locators) else None
        if isinstance(locator, dict):
            strategy = locator.get("strategy")
            value = locator.get("value")
            if strategy == "label":
                return page.get_by_label(value, exact=True)
            if strategy == "placeholder":
                return page.get_by_placeholder(value, exact=True)
            if strategy == "role":
                name = locator.get("name")
                return page.get_by_role(value, name=name, exact=True) if name else page.get_by_role(value)
    # 旧录制步骤只有文本 selector，不能直接把这两个前缀交给 Playwright。
    strategy, sep, value = selector.partition("=")
    if sep and strategy in {"label", "placeholder"}:
        if not value.strip():
            raise ValueError("标签或占位符定位文本不能为空")
        if strategy == "label":
            return page.get_by_label(value, exact=True)
        return page.get_by_placeholder(value, exact=True)
    return None


def web_locator(page: Any, params: dict[str, Any]) -> Any:
    selector = str(params.get("selector") or "").strip()
    locator = _semantic_locator(page, params, selector)
    return locator if locator is not None else page.locator(selector)


def locator_action(
    page: Any,
    params: dict[str, Any],
    action: Literal["click", "fill", "press", "hover", "select_option", "set_input_files"],
    *args: Any,
    **kwargs: Any,
) -> Any:
    """由调用方传入固定的动作名。普通选择器保持原有 Page 方法的匹配规则。"""
    selector = str(params.get("selector") or "").strip()
    locator = _semantic_locator(page, params, selector)
    if locator is not None:
        return getattr(locator, action)(*args, **kwargs)
    return getattr(page, action)(selector, *args, **kwargs)
