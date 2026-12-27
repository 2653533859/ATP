"""Validation and policy helpers for multi-step API scenarios."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession


class ApiScenarioError(ValueError):
    """Raised when API scenario orchestration metadata is invalid."""


@dataclass(frozen=True)
class ApiScenarioPolicy:
    failure_strategy: str = "continue"
    context_scope: str = "scenario"
    session_lifecycle: str = "isolated"


def build_api_scenario_policy(config: dict[str, Any]) -> ApiScenarioPolicy:
    failure_strategy = str(config.get("failure_strategy", "continue")).strip().lower()
    context_scope = str(config.get("context_scope", "scenario")).strip().lower()
    raw_session_lifecycle = config.get("session_lifecycle")
    session_lifecycle = (
        str(
            raw_session_lifecycle
            if raw_session_lifecycle is not None
            else "reuse"
            if config.get("reuse_api_session")
            else "isolated"
        )
        .strip()
        .lower()
    )
    if session_lifecycle == "isolated" and config.get("reuse_api_session"):
        session_lifecycle = "reuse"
    if failure_strategy not in {"continue", "stop", "skip_dependents"}:
        raise ApiScenarioError("failure_strategy 必须是 continue、stop 或 skip_dependents")
    if context_scope not in {"scenario", "step"}:
        raise ApiScenarioError("context_scope 必须是 scenario 或 step")
    if session_lifecycle not in {"isolated", "reuse"}:
        raise ApiScenarioError("session_lifecycle 必须是 isolated 或 reuse")
    return ApiScenarioPolicy(failure_strategy, context_scope, session_lifecycle)


def step_dependencies(step: object, index: int) -> list[int]:
    if not isinstance(step, dict):
        raise ApiScenarioError(f"第 {index + 1} 个 API 步骤必须是对象")
    raw = step.get("depends_on", [])
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ApiScenarioError(f"第 {index + 1} 个 API 步骤的 depends_on 必须是数组")
    result: list[int] = []
    for value in raw:
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise ApiScenarioError(f"第 {index + 1} 个 API 步骤依赖编号无效")
        try:
            dependency = int(value)
        except (TypeError, ValueError) as exc:
            raise ApiScenarioError(f"第 {index + 1} 个 API 步骤依赖编号无效") from exc
        if dependency < 0 or dependency >= index:
            raise ApiScenarioError(f"第 {index + 1} 个 API 步骤只能依赖更早的步骤")
        if dependency not in result:
            result.append(dependency)
    return result


_HTTP_TARGETS = {
    "status_code",
    "body",
    "header",
    "duration",
    "jsonpath",
    "body_contains",
    "response_header",
    "expression",
    "json_schema",
    "schema",
}
_TARGETS = {
    "http": _HTTP_TARGETS,
    "graphql": {"status_code", "body", "header", "duration", "graphql_errors"},
    "grpc": {"body", "duration", "grpc_status"},
    "receive": {"body", "raw"},
}
_UNARY = {"exists", "not_exists", "not_empty"}
_BINARY = {"eq", "ne", "neq", "contains", "gt", "lt"}


def _validate_schema_definition(raw: Any) -> None:
    from jsonschema import Draft202012Validator, SchemaError

    try:
        schema = json.loads(raw) if isinstance(raw, str) else raw
        Draft202012Validator.check_schema(schema)
    except (ValueError, TypeError, SchemaError) as exc:
        raise ApiScenarioError("JSON Schema 定义无效") from exc


def _schema_id(raw: Any) -> int:
    if isinstance(raw, str) and raw.isascii() and raw.isdigit() and len(raw) <= 10:
        raw = int(raw)
    if type(raw) is not int or not 0 < raw <= 2_147_483_647:
        raise ApiScenarioError("JSON Schema 资产 ID 无效")
    return raw


async def resolve_schema_assertions(db: AsyncSession, assertions: list[dict], project_id: int | None) -> list[dict]:
    """引用的 Schema 必须在首个请求之前完成项目归属和定义检查。"""
    from app.models.api_schema import ApiSchemaAsset

    resolved = []
    for assertion in assertions:
        item = dict(assertion)
        if item.get("schema_asset_id") is not None:
            if project_id is None:
                raise ApiScenarioError("JSON Schema 资产缺少项目上下文")
            asset = await db.get(ApiSchemaAsset, _schema_id(item["schema_asset_id"]))
            if asset is None or asset.project_id != project_id:
                raise ApiScenarioError("JSON Schema 资产不存在或不属于当前项目")
            _validate_schema_definition(asset.definition)
            item["schema"] = asset.definition
        resolved.append(item)
    return resolved


def validate_api_assertions(assertions: Any, protocol: str, *, mixed: bool = False) -> None:
    if not isinstance(assertions, list):
        raise ApiScenarioError("assertions 必须是数组")
    for item in assertions:
        if not isinstance(item, dict) or not isinstance(item.get("target"), str) or not item["target"].strip():
            raise ApiScenarioError("断言必须是包含 target 的对象")
        target = item["target"]
        # 混合协议还允许将响应字段路径直接写作 target。
        if not mixed and target not in _TARGETS.get(protocol, set()):
            raise ApiScenarioError(f"不支持的 {protocol} 断言目标 {target}")
        op = str(item.get("operator") or "eq").strip().lower()
        if item.get("schema_asset_id") is not None and target not in {"json_schema", "schema"}:
            raise ApiScenarioError("仅 Schema 断言可引用 Schema 资产")
        if (protocol == "http" or mixed) and target in {"json_schema", "schema"}:
            if not any(item.get(k) is not None for k in ("schema", "schema_asset_id", "expected")) or (
                item.get("operator") and op not in {"valid", "invalid"}
            ):
                raise ApiScenarioError("Schema 断言配置无效")
            if item.get("schema_asset_id") is not None:
                _schema_id(item["schema_asset_id"])
            else:
                _validate_schema_definition(item.get("schema", item.get("expected")))
            continue
        if protocol == "http" and (target == "expression" or op in {"expression", "safe_expression"}):
            if not str(item.get("expression") or item.get("expected") or "").strip():
                raise ApiScenarioError("表达式断言不能为空")
            continue
        if op not in _UNARY | _BINARY:
            raise ApiScenarioError(f"未知断言操作符 {op}")
        if op in _BINARY and "expected" not in item:
            raise ApiScenarioError(f"{target} 断言缺少 expected")
        if op in _BINARY and (target in {"status_code", "duration", "grpc_status"} or op in {"contains", "gt", "lt"}):
            if item["expected"] is None or not str(item["expected"]).strip():
                raise ApiScenarioError(f"{target} 断言期望值不能为空")
        if target in {"header", "response_header", "jsonpath"} and not str(item.get("expression") or "").strip():
            raise ApiScenarioError(f"{target} 断言缺少 expression")
