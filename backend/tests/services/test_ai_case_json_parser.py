"""AI 用例生成 JSON 数组解析容错单元测试。"""

from __future__ import annotations

import pytest

from app.services.ai_case.prompts import parse_llm_json_array


def test_parse_llm_json_array_ignores_prefix_notes_and_extra_data():
    raw = """[提示] 以下是生成的测试用例：
```json
[
  {"name": "正常登录", "case_type": "api", "priority": "P0"},
  {"name": "密码错误", "case_type": "api", "priority": "P1"}
]
```
[备注] 以上用例可直接保存。"""

    items = parse_llm_json_array(raw)
    assert len(items) == 2
    assert items[0]["name"] == "正常登录"
    assert items[1]["name"] == "密码错误"


def test_parse_llm_json_array_handles_trailing_extra_text_without_fences():
    raw = '[{"name": "创建订单", "case_type": "api"}] 额外说明文字 [参考]'
    items = parse_llm_json_array(raw)
    assert items == [{"name": "创建订单", "case_type": "api"}]


def test_parse_llm_json_array_salvages_complete_objects_when_truncated():
    truncated = """```json
[
  {"name": "用例一", "priority": "P0", "steps": [{"method": "GET", "url": "/a"}]},
  {"name": "用例二", "priority": "P1", "steps": [{"method": "POST", "url": "/b"}]},
  {"name": "被截断的第三条", "priority": "P2", "steps": [{"method": "DELE"""

    items = parse_llm_json_array(truncated)
    assert [item["name"] for item in items] == ["用例一", "用例二"]


def test_parse_llm_json_array_raises_when_no_valid_array_or_objects():
    with pytest.raises(ValueError):
        parse_llm_json_array("没有返回任何 JSON 内容")
    with pytest.raises(ValueError):
        parse_llm_json_array('[{"broken": ')
