"""用例运行只消费入队时的内容。访问权、用例资格和资产归属始终按当前数据库核验。"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import uuid4

from cryptography.fernet import InvalidToken
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.case_readiness import execution_block_reason
from app.core.encryption import decrypt, encrypt
from app.models.api_schema import ApiSchemaAsset
from app.models.apk import Apk
from app.models.case import CaseType, TestCase, TestRun
from app.models.dataset import TestDataset, TestDatasetVersion
from app.models.ios import IosApp
from app.models.project import Module, Project
from app.services.project_scope import get_project_role
from app.models.user import User
from app.models.user_project import ProjectRole, role_satisfies
from app.models.web_assets import WebElementAsset, WebPageObject, WebVisualBaseline


class ExecutionBindingError(ValueError):
    """可直接展示给触发者的错误，不包含配置、变量、对象地址和凭据。"""


def _digest(value: Any) -> str:
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def dataset_fingerprint(source: TestDataset | TestDatasetVersion) -> str:
    return _digest(
        [
            source.id,
            source.rows,
            source.storage_mode,
            source.object_name,
            source.schema_fields,
            source.validation_policy,
        ]
    )


async def _dataset_version(db: AsyncSession, case: TestCase, project_id: int) -> str | None:
    if case.dataset_id is None:
        return None
    dataset = await db.get(TestDataset, case.dataset_id, populate_existing=True)
    if dataset is None or dataset.project_id != project_id:
        return "missing"
    if case.dataset_version is None:
        return dataset_fingerprint(dataset)
    version = await db.scalar(
        select(TestDatasetVersion)
        .where(TestDatasetVersion.dataset_id == dataset.id, TestDatasetVersion.version == case.dataset_version)
        .execution_options(populate_existing=True)
    )
    return dataset_fingerprint(version) if version is not None else "missing"


# 版本号之外还核对执行字段，避免兼容旧接口更新时漏增版本。忽略失败计数等运行统计。
_ASSETS: dict[str, tuple[Any, tuple[str, ...]]] = {
    "page_object_id": (WebPageObject, ("version", "actions", "element_refs")),
    "element_asset_id": (WebElementAsset, ("version", "locator", "fallback_locators")),
    "baseline_id": (WebVisualBaseline, ("version", "object_name", "threshold", "pixel_threshold", "ignore_regions")),
    "schema_asset_id": (ApiSchemaAsset, ("version", "definition")),
    "apk_id": (Apk, ("object_name", "package_name", "version_code")),
    "ios_app_id": (IosApp, ("object_name", "bundle_id", "version_name")),
}


async def _asset_versions(db: AsyncSession, case: TestCase, project_id: int) -> tuple[dict[str, str], list[Any]]:
    ids: dict[str, set[int]] = {key: set() for key in _ASSETS}

    def include(key: str, raw: Any) -> None:
        if raw is None:
            return
        try:
            ids[key].add(int(raw))
        except (TypeError, ValueError, OverflowError):
            ids[key].add(-1)

    cfg = case.config or {}
    if case.case_type == CaseType.android:
        include("apk_id", cfg.get("apk_id"))
    if case.case_type == CaseType.ios:
        include("ios_app_id", cfg.get("ios_app_id"))
    steps = cfg["steps"] if isinstance(cfg.get("steps"), list) else [cfg]
    for step in steps:
        if not isinstance(step, dict):
            continue
        params = step["params"] if isinstance(step.get("params"), dict) else {}
        if case.case_type == CaseType.web:
            include("element_asset_id", params.get("element_asset_id"))
            if step.get("action") == "page_object":
                include("page_object_id", params.get("page_object_id"))
            if step.get("action") in {"visual_assert", "assert_visual_element"}:
                include("baseline_id", params.get("baseline_id"))
        assertions = step.get("assertions")
        if case.case_type == CaseType.api and isinstance(assertions, list):
            for assertion in assertions:
                if isinstance(assertion, dict):
                    include("schema_asset_id", assertion.get("schema_asset_id"))

    versions: dict[str, str] = {}
    loaded: list[Any] = []
    # 先解析页面对象，再批量加载它引用的元素和基线。
    for key, (model, fields) in _ASSETS.items():
        if not ids[key]:
            continue
        rows = (
            await db.scalars(
                select(model)
                .where(model.project_id == project_id, model.id.in_(ids[key]))
                .execution_options(populate_existing=True)
            )
        ).all()
        if len(rows) != len(ids[key]):
            versions[key] = "missing"
        for asset in rows:
            loaded.append(asset)
            versions[f"{key}:{asset.id}"] = _digest([getattr(asset, field) for field in fields])
            if key == "page_object_id":
                for ref in asset.element_refs or []:
                    if isinstance(ref, dict):
                        include("element_asset_id", ref.get("asset_id"))
                for action in asset.actions or []:
                    if isinstance(action, dict):
                        include("element_asset_id", action.get("asset_id"))
                        nested = action.get("params") or {}
                        if isinstance(nested, dict):
                            include("element_asset_id", nested.get("element_asset_id"))
                            include("baseline_id", nested.get("baseline_id"))
    return versions, loaded


async def bind_case_execution(
    db: AsyncSession,
    run: TestRun,
    case: TestCase,
    project_id: int,
    *,
    agent_replay: bool = False,
    dispatch_target: dict[str, Any] | None = None,
) -> None:
    """首次派发时同事务写入。子运行引用父快照，重试或回退不能用当前用例覆盖原快照。"""
    if run.parent_run_id is not None or run.__dict__.get("execution_snapshot") is not None:
        return
    # execution_snapshot 是延迟加载列。进程重启后不能依据实例字典判断数据库中尚未绑定。
    if inspect(run).has_identity and "execution_snapshot" not in run.__dict__:
        existing = await db.scalar(select(TestRun.execution_snapshot).where(TestRun.id == run.id).with_for_update())
        if existing is not None:
            return
    run.identity_token = run.identity_token or uuid4().hex
    assets, _ = await _asset_versions(db, case, project_id)
    mobile_target = None
    if case.dataset_id is not None and case.case_type in (CaseType.android, CaseType.ios):
        if dispatch_target and dispatch_target.get("_target_client_id"):
            # 仅保存路由解析器返回的目标，不能从可由用户或数据行设置的变量推断。
            mobile_target = dispatch_target
    data = {
        "format": 1,
        "identity": run.identity_token,
        "case_id": case.id,
        "project_id": project_id,
        "module_id": case.module_id,
        "actor": run.triggered_by,
        "case_type": case.case_type,
        "name": case.name,
        "config": case.config or {},
        "dataset_id": case.dataset_id,
        "dataset_version": case.dataset_version,
        "dataset": await _dataset_version(db, case, project_id),
        "assets": assets,
        "replay": agent_replay,
        "mobile_target": mobile_target,
    }
    run.execution_snapshot = encrypt(json.dumps(data, ensure_ascii=False))


async def _snapshot(db: AsyncSession, run: TestRun) -> dict[str, Any]:
    root = run
    for _ in range(3):  # 一层数据集和一层设备/浏览器矩阵
        if root.parent_run_id is None:
            break
        parent = await db.get(TestRun, root.parent_run_id)
        if parent is None or parent.case_id != run.case_id or parent.triggered_by != run.triggered_by:
            raise ExecutionBindingError("父运行已失效，请重新发起运行")
        root = parent
    raw = await db.scalar(select(TestRun.execution_snapshot).where(TestRun.id == root.id))
    if not raw:
        raise ExecutionBindingError("排队任务缺少用例快照，请重新发起运行")
    try:
        data = json.loads(decrypt(raw))
    except (TypeError, ValueError, InvalidToken):
        raise ExecutionBindingError("排队任务的用例快照不可读，请重新发起运行") from None
    if (
        not isinstance(data, dict)
        or data.get("format") != 1
        or data.get("identity") != root.identity_token
        or data.get("actor") != run.triggered_by
        or data.get("case_id") != run.case_id
    ):
        raise ExecutionBindingError("运行与用例快照不匹配，请重新发起运行")
    return data


async def execution_case(db: AsyncSession, run: TestRun) -> TestCase:
    """返回不附着于 Session 的用例，避免旧版本回写到用户正在编辑的用例。"""
    data = await _snapshot(db, run)
    current = await db.get(TestCase, run.case_id, populate_existing=True)
    if current is None or current.module_id != data["module_id"] or current.case_type != data["case_type"]:
        raise ExecutionBindingError("用例已删除、移动或更换类型，请重新发起运行")
    if reason := execution_block_reason(current):
        if not data.get("replay") or current.status != "draft" or current.review_status != "pending":
            raise ExecutionBindingError(reason)
    pid = data["project_id"]
    module = await db.get(Module, current.module_id, populate_existing=True)
    project = await db.get(Project, pid, populate_existing=True)
    if not module or module.project_id != pid or not project or project.status == "archived":
        raise ExecutionBindingError("项目已变更或归档，无法继续执行")
    actor = await db.get(User, run.triggered_by, populate_existing=True)
    role = await get_project_role(db, actor, pid) if actor and actor.is_active else None
    if role is None or not role_satisfies(role, ProjectRole.editor):
        raise ExecutionBindingError("触发用户已停用或不再具有项目执行权限")
    case = TestCase(
        id=current.id,
        module_id=current.module_id,
        case_type=current.case_type,
        name=data["name"],
        status=current.status,
        review_status=current.review_status,
        automation_status=current.automation_status,
        config=data["config"],
        dataset_id=data["dataset_id"],
        dataset_version=data["dataset_version"],
    )
    fingerprint = await _dataset_version(db, case, pid)
    if fingerprint == "missing" or fingerprint != data["dataset"]:
        raise ExecutionBindingError("排队时的数据集版本已变更或不可用，请重新发起运行")
    assets, loaded = await _asset_versions(db, case, pid)
    if "missing" in assets.values() or assets != data["assets"]:
        raise ExecutionBindingError("排队时的用例资产已变更或不可用，请重新发起运行")
    # Session 默认弱引用实体，保持强引用使本次执行中的 db.get 使用已核对的同一版本。
    case.__dict__["_execution_assets"] = loaded
    case.__dict__["_execution_dataset"] = fingerprint
    case.__dict__["_execution_mobile_target"] = data.get("mobile_target")
    return case
