"""统一压测参数、执行器限制、环境与节点校验。"""

from __future__ import annotations

import json
import math
import os
import re
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.encryption import decrypt_env_vars
from app.models.environment import Environment, EnvVariable
from app.models.performance import PerformanceTest
from app.models.performance_node import PerformanceNode
from app.services.performance_dataset import (
    PerformanceDatasetBindingError,
    load_dataset_rows,
    resolve_dataset_binding,
    serialize_dataset_rows,
)
from app.services.performance_executor import (
    PerformanceExecutorError,
    ensure_ready_executor,
    node_supports_executor,
)
from app.services.performance_grpc import GrpcPerformanceOptionsError, target_hostname, validate_grpc_options
from app.services.performance_metric_boundary import PerformanceMetricBoundaryError, build_metric_boundary
from app.services.performance_node import (
    PerformanceNodeConstraintError,
    active_run_count,
    effective_node_status,
    node_has_capacity,
    validate_node_options,
)
from app.services.performance_ramp import PerformanceRampError, expand_auto_ramp
from app.services.performance_runtime import build_options_snapshot as create_snapshot


class PerformanceValidationError(ValueError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


_TARGET_ENV_KEYS = {"TARGET_URL", "BASE_URL", "URL"}
_DURATION_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(ms|s|m|h)?\s*$", re.IGNORECASE)
_SENSITIVE_ENV_KEY_RE = re.compile(
    r"(?:token|secret|password|passwd|api[_-]?key|credential|authorization|cookie)", re.IGNORECASE
)


def validate_environment_overrides(options: dict | None) -> None:
    env = (options or {}).get("env") if isinstance(options, dict) else None
    if not isinstance(env, dict):
        return
    for key, value in env.items():
        if _SENSITIVE_ENV_KEY_RE.search(str(key)) and str(value).strip():
            raise PerformanceValidationError(
                status_code=400,
                detail=f"敏感变量 {key} 必须通过所选环境注入，不能直接写入压测参数",
            )


async def load_environment_variables(db: AsyncSession, environment_id: int, project_id: int) -> tuple[dict, set[str]]:
    """Load environment variables for validation without exposing secret values in the run snapshot."""
    environment = await db.get(Environment, environment_id)
    if environment is None:
        raise PerformanceValidationError(status_code=404, detail="目标环境不存在")
    if environment.project_id != project_id:
        raise PerformanceValidationError(status_code=400, detail="目标环境不属于当前项目")

    result = await db.execute(select(EnvVariable).where(EnvVariable.env_id == environment_id))
    variables = result.scalars().all()
    return decrypt_env_vars(variables), {variable.key for variable in variables if variable.is_secret}


def build_options_snapshot(
    default_options: dict | None,
    override: dict | None,
    environment_values: dict,
    secret_keys: set[str],
) -> tuple[dict, dict]:
    """Return a safe persisted snapshot and the full runtime options used for validation."""
    try:
        return create_snapshot(default_options, override, environment_values, secret_keys)
    except PerformanceRampError as exc:
        raise PerformanceValidationError(status_code=400, detail=str(exc)) from exc


def parse_duration_seconds(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        parsed = float(value)
        return parsed if math.isfinite(parsed) and parsed >= 0 else None
    if not isinstance(value, str):
        return None
    match = _DURATION_RE.match(value)
    if not match:
        return None
    amount = float(match.group(1))
    unit = (match.group(2) or "s").lower()
    if unit == "ms":
        return amount / 1000
    if unit == "m":
        return amount * 60
    if unit == "h":
        return amount * 3600
    return amount


def validate_duration_fields(options: dict) -> None:
    for key in ("duration", "run_time", "duration_seconds"):
        if key in options and options[key] is not None and parse_duration_seconds(options[key]) is None:
            raise PerformanceValidationError(status_code=400, detail=f"压测 {key} 必须是非负有限时长")

    stages = options.get("stages")
    if not isinstance(stages, list):
        return
    for index, stage in enumerate(stages):
        if not isinstance(stage, dict) or stage.get("duration") is None:
            continue
        if parse_duration_seconds(stage["duration"]) is None:
            raise PerformanceValidationError(
                status_code=400, detail=f"压测 stages[{index}].duration 必须是非负有限时长"
            )


def max_vus_from_options(options: dict) -> int:
    candidates: list[int] = []
    try:
        if options.get("vus") is not None:
            candidates.append(int(options["vus"]))
    except (TypeError, ValueError):
        pass
    try:
        if options.get("users") is not None:
            candidates.append(int(options["users"]))
    except (TypeError, ValueError):
        pass
    try:
        if options.get("concurrency") is not None:
            candidates.append(int(options["concurrency"]))
    except (TypeError, ValueError):
        pass
    for stage in options.get("stages") or []:
        if not isinstance(stage, dict) or stage.get("target") is None:
            continue
        try:
            candidates.append(int(stage["target"]))
        except (TypeError, ValueError):
            continue
    return max(candidates or [0])


def max_duration_from_options(options: dict) -> float:
    candidates: list[float] = []
    duration = parse_duration_seconds(options.get("duration"))
    if duration is not None:
        candidates.append(duration)
    for stage in options.get("stages") or []:
        if not isinstance(stage, dict):
            continue
        stage_duration = parse_duration_seconds(stage.get("duration"))
        if stage_duration is not None:
            candidates.append(stage_duration)
    if options.get("stages"):
        return sum(candidates)
    run_time = parse_duration_seconds(options.get("run_time"))
    if run_time is not None:
        candidates.append(run_time)
    duration_seconds = options.get("duration_seconds")
    if isinstance(duration_seconds, (int, float)):
        candidates.append(float(duration_seconds))
    return max(candidates or [0.0])


def target_hosts_from_options(options: dict) -> set[str]:
    hosts: set[str] = set()
    grpc_host = target_hostname(options.get("target"))
    if grpc_host:
        hosts.add(grpc_host)
    direct_host = options.get("host")
    if isinstance(direct_host, str):
        parsed = urlparse(direct_host)
        if parsed.hostname:
            hosts.add(parsed.hostname.lower())
    raw_env = options.get("env")
    env = raw_env if isinstance(raw_env, dict) else {}
    for key, value in env.items():
        if str(key).upper() not in _TARGET_ENV_KEYS or not isinstance(value, str):
            continue
        parsed = urlparse(value)
        if parsed.hostname:
            hosts.add(parsed.hostname.lower())
    target_metrics = options.get("target_metrics")
    if isinstance(target_metrics, dict):
        target_url = target_metrics.get("prometheus_url") or target_metrics.get("url")
        target_env_key = target_metrics.get("url_env")
        if not target_url and isinstance(target_env_key, str):
            target_url = env.get(target_env_key) or os.getenv(target_env_key)
        if isinstance(target_url, str):
            parsed = urlparse(target_url)
            if parsed.hostname:
                hosts.add(parsed.hostname.lower())
    raw_rows = env.get("ATP_DATASET_JSON")
    if isinstance(raw_rows, str):
        try:
            rows = json.loads(raw_rows)
        except json.JSONDecodeError:
            rows = []
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, dict):
                    continue
                for key, value in row.items():
                    if str(key).upper() not in _TARGET_ENV_KEYS or not isinstance(value, str):
                        continue
                    parsed = urlparse(value)
                    if parsed.hostname:
                        hosts.add(parsed.hostname.lower())
    return hosts


def allowed_performance_hosts() -> set[str]:
    return {item.strip().lower() for item in settings.PERFORMANCE_TARGET_ALLOWLIST.split(",") if item.strip()}


def host_allowed(host: str, allowed: set[str]) -> bool:
    return not allowed or host in allowed or any(host.endswith(f".{item}") for item in allowed)


def validate_performance_options(options: dict, executor: str = "k6") -> None:
    try:
        ensure_ready_executor(executor)
    except PerformanceExecutorError as exc:
        raise PerformanceValidationError(status_code=400, detail=str(exc)) from exc
    if not isinstance(options, dict):
        raise PerformanceValidationError(status_code=400, detail="压测 options 必须是 JSON 对象")
    try:
        normalized_options = expand_auto_ramp(options)
    except PerformanceRampError as exc:
        raise PerformanceValidationError(status_code=400, detail=str(exc)) from exc
    validate_duration_fields(normalized_options)
    try:
        build_metric_boundary(normalized_options)
    except PerformanceMetricBoundaryError as exc:
        raise PerformanceValidationError(status_code=400, detail=str(exc)) from exc
    if executor == "grpc":
        try:
            normalized_options = validate_grpc_options(normalized_options)
        except GrpcPerformanceOptionsError as exc:
            raise PerformanceValidationError(status_code=400, detail=str(exc)) from exc
    max_vus = max_vus_from_options(normalized_options)
    if max_vus > settings.PERFORMANCE_MAX_VUS:
        raise PerformanceValidationError(
            status_code=400,
            detail=f"压测 VUs 超过上限 {settings.PERFORMANCE_MAX_VUS}",
        )
    max_duration = max_duration_from_options(normalized_options)
    if max_duration > settings.PERFORMANCE_MAX_DURATION_SECONDS:
        raise PerformanceValidationError(
            status_code=400,
            detail=f"压测 duration 超过上限 {settings.PERFORMANCE_MAX_DURATION_SECONDS}s",
        )
    allowed = allowed_performance_hosts()
    blocked = sorted(host for host in target_hosts_from_options(normalized_options) if not host_allowed(host, allowed))
    if blocked:
        raise PerformanceValidationError(status_code=400, detail=f"压测目标域名不在 allowlist: {', '.join(blocked)}")


async def resolve_performance_node(
    db: AsyncSession,
    node_id: int | None,
    runtime_options: dict,
    executor: str = "k6",
) -> PerformanceNode | None:
    if node_id is None:
        return None
    # Keep the node row locked until the caller commits the newly created run.
    # Without this, concurrent API replicas can all observe the same free slot
    # and oversubscribe max_concurrency before any of their runs is committed.
    node = await db.get(PerformanceNode, node_id, with_for_update=True)
    if node is None:
        raise PerformanceValidationError(status_code=404, detail="性能压测节点不存在")
    if effective_node_status(node) != "online":
        raise PerformanceValidationError(status_code=409, detail="性能压测节点当前不在线或未启用")
    if not node_supports_executor(node, executor):
        raise PerformanceValidationError(status_code=409, detail=f"性能压测节点不支持 {executor} 执行器")
    try:
        validate_node_options(runtime_options, node, executor=executor)
    except PerformanceNodeConstraintError as exc:
        raise PerformanceValidationError(status_code=400, detail=str(exc)) from exc
    if not await node_has_capacity(db, node):
        raise PerformanceValidationError(status_code=409, detail="性能压测节点并发容量已满")
    return node


async def select_ha_pool(db: AsyncSession, node_ids: list[int], count: int, options: dict, executor: str):
    """Lock candidates in a stable order and check the largest shard against each node."""
    from app.services.performance_circuit_breaker import select_ha_performance_nodes

    candidates = []
    for node_id in sorted(node_ids):
        try:
            node = await resolve_performance_node(db, node_id, options, executor)
        except PerformanceValidationError as exc:
            if exc.status_code == 404:
                raise
            continue
        if node is not None:
            candidates.append({"node": node, "status": "online", "active_runs": await active_run_count(db, node.id)})
    plan = select_ha_performance_nodes(candidates, count)
    if plan["status"] != "ready":
        raise PerformanceValidationError(409, "满足分片负载、执行器和网络限制的在线节点不足")
    return [item["node"] for item in plan["primaries"]], [item["node"].id for item in plan["standbys"]]


async def resolve_performance_dataset(
    db: AsyncSession,
    dataset_id: int | None,
    project_id: int,
) -> tuple[int, int | None] | None:
    try:
        return await resolve_dataset_binding(db, dataset_id, project_id)
    except PerformanceDatasetBindingError as exc:
        raise PerformanceValidationError(status_code=400, detail=str(exc)) from exc


async def add_dataset_runtime_options(
    db: AsyncSession,
    options: dict,
    dataset_binding: tuple[int, int | None] | None,
) -> dict:
    if dataset_binding is None:
        return options
    try:
        rows = await load_dataset_rows(db, dataset_binding[0], dataset_binding[1])
    except PerformanceDatasetBindingError as exc:
        raise PerformanceValidationError(400, str(exc)) from exc
    enriched = dict(options)
    env = dict(options.get("env") or {})
    env["ATP_DATASET_JSON"] = serialize_dataset_rows(rows)
    enriched["env"] = env
    return enriched


async def prepare_performance_run(
    db: AsyncSession,
    test: PerformanceTest,
    environment_id: int | None,
    options: dict | None,
    *,
    extra_vars: dict | None = None,
) -> tuple[dict, dict, tuple[int, int | None] | None]:
    """返回持久化快照、仅供校验的参数和绑定的数据集版本。"""
    validate_environment_overrides(test.default_options)
    validate_environment_overrides(options)
    values: dict = {}
    secret_keys: set[str] = set()
    if environment_id is not None:
        values, secret_keys = await load_environment_variables(db, environment_id, test.project_id)
    if extra_vars:
        values = {**values, **extra_vars}
        secret_keys.update(extra_vars)
    snapshot, runtime = build_options_snapshot(test.default_options, options, values, secret_keys)
    binding = await resolve_performance_dataset(db, getattr(test, "dataset_id", None), test.project_id)
    validation = await add_dataset_runtime_options(db, runtime, binding)
    validate_performance_options(validation, getattr(test, "executor", "k6"))
    return snapshot, validation, binding
