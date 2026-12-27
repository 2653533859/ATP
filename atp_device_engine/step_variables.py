"""桌面和 Worker 共用的低代码步骤插值，变量值只解释一次。"""

from __future__ import annotations

# 两端分别打包。修改时请同步 backend/app/services 和 atp_device_engine 下的同名文件。

import json
import re
from copy import deepcopy
from typing import Any

_TOKEN = re.compile(r"\{\{\s*([^{}\s]+)\s*\}\}")
_JSON_FIELDS = {"json", "body", "data", "payload", "variables"}


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (bool, dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def render_step_text(text: str, context: dict[str, Any], *, predicate: bool = False) -> str:
    def substitute(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in context:
            return match.group(0)
        result = _text(context[key])
        if predicate:
            return result.replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")
        return result

    return _TOKEN.sub(substitute, text) if text and "{{" in text else text


def render_step_params(value: Any, context: dict[str, Any], *, structured: bool = False) -> Any:
    """文本参数始终为文本，JSON 字段内的完整占位符保留类型。"""
    if isinstance(value, str):
        if structured and (match := _TOKEN.fullmatch(value)) and match.group(1) in context:
            return deepcopy(context[match.group(1)])
        return render_step_text(value, context)
    if isinstance(value, list):
        return [render_step_params(item, context, structured=structured) for item in value]
    if isinstance(value, dict):
        predicate = str(value.get("strategy") or "").strip().lower() == "predicate"
        return {
            key: (
                render_step_text(item, context, predicate=True)
                if predicate and key == "value" and isinstance(item, str)
                else render_step_params(item, context, structured=structured or key in _JSON_FIELDS)
            )
            for key, item in value.items()
        }
    return value
