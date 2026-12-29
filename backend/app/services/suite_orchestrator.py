import asyncio
import logging
from app.core.case_readiness import execution_block_reason
from app.core.config import settings
from app.services.local_group_control import group_completion_state, is_group_cancelled, record_suite_stop_request
from app.services.api_hooks import ApiHookError, execute_api_hooks

logger = logging.getLogger(__name__)


from app.services.run_metrics import record_run_outcome as _record_run_outcome


def normalize_suite_config(config: dict | None) -> dict:
    raw = config if isinstance(config, dict) else {}
    execution_mode = raw.get("execution_mode")
    if execution_mode not in {"sequential", "parallel"}:
        execution_mode = "sequential"

    max_workers = raw.get("max_workers", 5)
    try:
        max_workers = int(max_workers)
    except (TypeError, ValueError):
        max_workers = 5
    max_workers = max(1, min(max_workers, 20))

    fail_strategy = raw.get("fail_strategy")
    if fail_strategy not in {"fast-fail", "continue", "require-minimum-pass-rate"}:
        fail_strategy = "continue"

    min_pass_rate = raw.get("min_pass_rate", 0.8)
    try:
        min_pass_rate = float(min_pass_rate)
    except (TypeError, ValueError):
        min_pass_rate = 0.8
    min_pass_rate = max(0.0, min(min_pass_rate, 1.0))

    return {
        "execution_mode": execution_mode,
        "max_workers": max_workers,
        "fail_strategy": fail_strategy,
        "min_pass_rate": min_pass_rate,
    }


def suite_run_should_stop(counts: dict, total: int, fail_strategy: str, min_pass_rate: float) -> bool:
    if total <= 0:
        return False
    if fail_strategy == "fast-fail":
        return counts["failed"] > 0 or counts["error"] > 0
    if fail_strategy != "require-minimum-pass-rate":
        return False

    remaining = total - counts["total"]
    max_possible_passed = counts["passed"] + remaining
    return (max_possible_passed / total) < min_pass_rate


async def create_case_run(db, suite_run, case_id: int):
    from app.models.case import RunStatus, TestRun

    case_run = TestRun(
        case_id=case_id,
        triggered_by=suite_run.triggered_by,
        trace_id=suite_run.trace_id,
        status=RunStatus.pending,
        environment=suite_run.environment,
    )
    db.add(case_run)
    await db.flush()
    from app.services.group_execution import record_child

    await record_child(db, kind="suite", parent=suite_run, child=case_run)
    await db.commit()
    await db.refresh(case_run)
    return case_run


async def _extract_case_run_error(db, case_run) -> str | None:
    direct = getattr(case_run, "error_message", None)
    if isinstance(direct, str) and direct.strip():
        return direct.strip()[:500]
    status_val = getattr(getattr(case_run, "status", None), "value", getattr(case_run, "status", None))
    run_id = getattr(case_run, "id", None)
    if status_val in {"failed", "error"} and run_id and hasattr(db, "execute"):
        try:
            from sqlalchemy import select
            from app.models.case import RunStatus, StepResult, TestRun

            stmt = (
                select(StepResult.error_message)
                .where(StepResult.run_id == run_id, StepResult.error_message.isnot(None))
                .order_by(StepResult.step_index.asc())
                .limit(1)
            )
            step_err = (await db.execute(stmt)).scalar_one_or_none()
            if isinstance(step_err, str) and step_err.strip():
                return step_err.strip()[:500]

            child_stmt = (
                select(TestRun.id, TestRun.error_message)
                .where(
                    TestRun.parent_run_id == run_id,
                    TestRun.status.in_([RunStatus.failed, RunStatus.error]),
                )
                .order_by(TestRun.iteration_index.asc(), TestRun.id.asc())
                .limit(1)
            )
            child_row = (await db.execute(child_stmt)).first()
            if child_row is not None:
                child_id, child_err = child_row[0], child_row[1]
                if isinstance(child_err, str) and child_err.strip():
                    return child_err.strip()[:500]
                child_step_stmt = (
                    select(StepResult.error_message)
                    .where(StepResult.run_id == child_id, StepResult.error_message.isnot(None))
                    .order_by(StepResult.step_index.asc())
                    .limit(1)
                )
                child_step_err = (await db.execute(child_step_stmt)).scalar_one_or_none()
                if isinstance(child_step_err, str) and child_step_err.strip():
                    return child_step_err.strip()[:500]
        except Exception:
            logger.debug("Failed to inspect StepResult error for case_run %s", run_id, exc_info=True)
    return None


class _DispatchOwnershipLost(Exception):
    """已派发的子运行或父级不再属于当前编排器。"""


async def _wait_for_dispatched_case(db, suite_run, child, case, *, client_job_id: int | None) -> bool:
    """等待桌面或专用 Worker 回写。只有当前编排器标记了 Worker 超时才返回 True。"""
    from sqlalchemy import select
    from app.models.case import CaseType, RunStatus, TestRun

    active = {RunStatus.pending, RunStatus.running}
    # 固定派发时的身份。按主键反复 refresh 会让旧编排器接管同编号的新运行。
    owned = (
        select(TestRun)
        .where(TestRun.id == child.id, TestRun.identity_token == child.identity_token)
        .execution_options(populate_existing=True)
    )

    async def refresh_child(*, lock: bool = False) -> None:
        if await db.scalar(owned.with_for_update() if lock else owned) is None:
            raise _DispatchOwnershipLost

    async def cancel_client(job_id: int) -> bool:
        from app.services.desktop_client_service import request_cancel_dispatch_job

        try:
            await request_cancel_dispatch_job(db, job_id)
        except Exception:
            # 通知可能在桌面端已提交结果后才失败。只允许本次仍在执行的子任务写入通知错误。
            await refresh_child(lock=True)
            if child.status in active:
                raise
            logger.warning("桌面端子任务 %s 已结束，未覆盖终态", child.id, exc_info=True)
            await db.commit()
            return False
        return True

    cancel_sent = False
    deadline = asyncio.get_running_loop().time() + max(1, settings.SUITE_CHILD_TASK_TIMEOUT_SECONDS)
    while asyncio.get_running_loop().time() < deadline:
        if not cancel_sent and await asyncio.to_thread(
            is_group_cancelled, "suite", suite_run.id, suite_run.identity_token
        ):
            # 停止信号还可能是父级已失效。只有数据库确认用户请求且子运行仍有效时才通知执行端。
            confirmed = await record_suite_stop_request(db, suite_run, child)
            await refresh_child()
            if child.status not in active:
                return False
            if not confirmed:
                raise _DispatchOwnershipLost
            if client_job_id is not None:
                if not await cancel_client(client_job_id):
                    return False
                cancel_sent = True
            else:
                from app.services.web_run_control import request_cancel as request_case_run_cancel

                try:
                    await asyncio.to_thread(request_case_run_cancel, child.id)
                    cancel_sent = True
                except Exception:
                    logger.warning("套件取消通知子任务 %s 失败", child.id, exc_info=True)
                # 低代码执行器会轮询停止信号，保留它提交真实断言失败或取消终态的机会。
                await refresh_child(lock=True)
                cooperative = case.case_type == CaseType.web or (
                    case.case_type == CaseType.android and isinstance(case.config, dict) and "steps" in case.config
                )
                wait_for_worker = cancel_sent and cooperative and child.status == RunStatus.running
                if not wait_for_worker and child.status in active:
                    child.status = RunStatus.cancelled
                    child.error_message = "套件已取消"
                await db.commit()
                if not wait_for_worker:
                    return False
        await asyncio.sleep(0.2)
        await refresh_child()
        if child.status not in active:
            return False

    if client_job_id is None:
        from app.services.worker_child_control import timeout_worker_child

        timed_out = await timeout_worker_child(db, child, "专用 Worker 执行超时")
        await refresh_child()
        return timed_out
    if not cancel_sent and not await cancel_client(client_job_id):
        return False
    await refresh_child(lock=True)
    if child.status in active or child.status == RunStatus.cancelled:
        child.status = RunStatus.cancelled if cancel_sent else RunStatus.error
        child.error_message = "套件已取消" if cancel_sent else "桌面端执行超时，已请求停止，请确认执行端已停止后再重试"
    await db.commit()
    return False


async def execute_case_run(
    db,
    suite_run,
    case,
    extra_vars: dict,
    *,
    route_to_worker: bool = False,
    run_case_task=None,
    dispatch_case_fn=None,
    record_outcome_fn=None,
) -> dict:
    from app.models.case import RunStatus

    case_run = await create_case_run(db, suite_run, case.id)

    try:
        from app.models.case import CaseType
        from app.models.project import Module
        from app.services.case_execution_binding import bind_case_execution, execution_case
        from app.services.device_resolution import DeviceResolutionError
        from app.services.execution_routing import enqueue_case_run, resolve_android_case_dispatch_target

        queue_override: str | None = None
        worker_meta: dict = {}
        dispatch_vars = dict(extra_vars or {})
        if getattr(case, "case_type", None) in {CaseType.android, CaseType.ios}:
            try:
                queue_override, worker_meta = await resolve_android_case_dispatch_target(
                    db,
                    case,
                    dispatch_vars,
                )
                if worker_meta:
                    dispatch_vars = {**dispatch_vars, **worker_meta}
            except DeviceResolutionError as exc:
                case_run.status = RunStatus.error
                case_run.error_message = f"{exc.code}: {exc.message}"
                await db.commit()
                return {
                    "case_id": case.id,
                    "run_id": case_run.id,
                    "status": RunStatus.error.value,
                    "error": case_run.error_message,
                }

        is_client_dispatch = bool(queue_override and queue_override.startswith("client:"))
        module = None
        if getattr(case, "module_id", None) is not None:
            module = await db.get(Module, case.module_id)
            if not module:
                raise ValueError("套件用例所属模块不存在")
            # 即使当前 Worker 直接执行，后续数据集或设备矩阵的子任务也会按根运行读取快照。
            await bind_case_execution(db, case_run, case, module.project_id, dispatch_target=worker_meta)
        # 套件本身就在 Worker 上，桌面数据集由当前编排进程展开，避免投回正在等待的队列。
        if (
            worker_meta.get("_target_client_id")
            and not is_client_dispatch
            and getattr(case, "dataset_id", None) is not None
        ):
            route_to_worker = False
            extra_vars = dispatch_vars

        timed_out = False
        if route_to_worker or is_client_dispatch:
            client_job_id = None
            if is_client_dispatch:
                from app.models.user import User
                from app.services.desktop_client_service import enqueue_client_case_dispatch

                actor = await db.get(User, getattr(suite_run, "triggered_by", None))
                if actor is None:
                    raise RuntimeError("套件触发用户不存在，无法派发桌面端任务")
                job = await enqueue_client_case_dispatch(
                    db,
                    user=actor,
                    case=case,
                    run=case_run,
                    project_id=module.project_id if module else int(getattr(suite_run, "project_id", 0) or 0),
                    device_id=int(worker_meta["device_id"]) if worker_meta.get("device_id") is not None else None,
                    device_serial=str(worker_meta.get("device_serial") or "") or None,
                    platform=str(worker_meta.get("platform") or "android"),
                    extra_vars=dispatch_vars,
                )
                client_job_id = job.id
            else:
                if run_case_task is None:
                    from app.worker.tasks import run_test_case

                    run_case_task = run_test_case

                if module is not None:
                    await db.commit()
                if queue_override:
                    enqueue_case_run(
                        run_case_task,
                        case_run.id,
                        dispatch_vars,
                        suite_run.trace_id,
                        case.case_type,
                        queue_override=queue_override,
                    )
                else:
                    enqueue_case_run(run_case_task, case_run.id, dispatch_vars, suite_run.trace_id, case.case_type)
            timed_out = await _wait_for_dispatched_case(db, suite_run, case_run, case, client_job_id=client_job_id)
        else:
            if dispatch_case_fn is None:
                from app.worker.case_dispatch import dispatch_case

                dispatch_case_fn = dispatch_case

            case_run.status = RunStatus.running
            await db.commit()
            if module is not None:
                case = await execution_case(db, case_run)
            if getattr(case, "dataset_id", None) is not None and getattr(case_run, "parent_run_id", None) is None:
                from app.worker.tasks import _execute_parameterized

                await _execute_parameterized(
                    db,
                    case_run,
                    case,
                    extra_vars,
                    dispatch_case_fn=dispatch_case_fn,
                    record_parent_outcome=False,
                )
            else:
                await dispatch_case_fn(db, case_run, case, extra_vars)
            await db.refresh(case_run)
        # Celery 子任务在其 Worker 记录终态，父编排只记录本地、桌面或超时任务。
        if not route_to_worker or is_client_dispatch or timed_out:
            (record_outcome_fn or _record_run_outcome)("case", case_run.status)
    except _DispatchOwnershipLost:
        return {
            "case_id": case.id,
            "case_name": case.name,
            "run_id": None,
            "status": "error",
            "error": "执行归属无法确认，已停止跟踪子任务",
        }
    except Exception as e:
        logger.exception(f"Suite case {case.id} run failed: {e}")
        case_run.status = RunStatus.error
        case_run.error_message = str(e)[:500]
        await db.commit()
        (record_outcome_fn or _record_run_outcome)("case", case_run.status)

    error_text = await _extract_case_run_error(db, case_run)
    payload: dict = {
        "case_id": case.id,
        "case_name": case.name,
        "run_id": case_run.id,
        "status": case_run.status.value,
    }
    if error_text:
        payload["error"] = error_text
    if case_run.status == RunStatus.cancelled and getattr(case_run, "suite_cancel_requested", False):
        payload["suite_cancel_requested"] = True
    return payload


async def mark_flaky_case_results(db, case_run_results: list[dict]) -> None:
    from app.services.flaky_detector import get_flaky_stats_for_cases

    case_ids = [cid for cid in (item.get("case_id") for item in case_run_results) if isinstance(cid, int)]
    if not case_ids:
        return

    # 运行刚结束，缓存里的统计不含本次子运行；此处必须读库，否则会把运行前的
    # flaky 结论写进本次结果（缓存 TTL 见 flaky_detector）。
    stats = await get_flaky_stats_for_cases(db, case_ids, use_cache=False)

    for result in case_run_results:
        case_id = result.get("case_id")
        if not isinstance(case_id, int):
            continue
        item_stats = stats.get(case_id)
        if not item_stats:
            continue
        result["flaky"] = bool(item_stats.get("is_flaky", False))
        result["flaky_failure_rate"] = float(item_stats.get("failure_rate", 0.0))


def _new_parallel_session():
    from app.core.database import AsyncSessionLocal

    return AsyncSessionLocal()


async def execute_suite_cases(
    db,
    suite_run,
    suite,
    extra_vars: dict,
    *,
    execution_queue: str = "default",
    run_case_task=None,
    execute_case_fn=None,
    mark_flaky_fn=None,
    is_cancelled_fn=None,
    new_parallel_session_fn=None,
) -> bool:
    """返回是否仍可提交本次套件的结果，已被其他执行者接管时返回 False。"""
    if execute_case_fn is None:
        execute_case_fn = execute_case_run
    if mark_flaky_fn is None:
        mark_flaky_fn = mark_flaky_case_results
    if is_cancelled_fn is None:
        is_cancelled_fn = is_group_cancelled
    if new_parallel_session_fn is None:
        new_parallel_session_fn = _new_parallel_session
    from app.models.case import CaseType, TestCase
    from app.models.suite import SuiteRunStatus
    from app.services.execution_routing import suite_child_needs_worker

    case_items = sorted(suite.case_ids or [], key=lambda x: x.get("sort", 0))
    suite_config = normalize_suite_config(suite.config)
    total_cases = len(case_items)
    if not total_cases:
        suite_run.status = SuiteRunStatus.error
        suite_run.error_message = "套件中没有用例"
        suite_run.case_run_ids = []
        suite_run.result_summary = {"total": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0, **suite_config}
        return True
    case_run_results: list[dict] = []
    counts = {"total": 0, "passed": 0, "failed": 0, "error": 0, "skipped": 0}
    raw_config = suite.config if isinstance(suite.config, dict) else {}
    shared_variables = (
        raw_config.get("shared_variables") if isinstance(raw_config.get("shared_variables"), dict) else {}
    )
    fixture_context: dict = {**(shared_variables or {}), **(extra_vars or {})}
    fixtures = raw_config.get("fixtures") if isinstance(raw_config.get("fixtures"), dict) else {}
    setup_summary: list[dict] = []
    teardown_summary: list[dict] = []
    fixture_error: str | None = None
    try:
        if not await asyncio.to_thread(is_cancelled_fn, "suite", suite_run.id, suite_run.identity_token):
            setup_summary = await asyncio.to_thread(
                execute_api_hooks,
                fixtures.get("setup") if isinstance(fixtures, dict) else None,
                fixture_context,
            )
    except ApiHookError as exc:
        fixture_error = f"Suite Fixture setup 失败: {exc}"

    remote_case_ids: set[int] = set()
    android_case_ids: set[int] = set()
    for item in case_items:
        case_id = item.get("case_id")
        if not case_id:
            continue
        case = await db.get(TestCase, case_id)
        if case is not None:
            ctype = getattr(case, "case_type", None)
            if ctype == CaseType.android:
                android_case_ids.add(case_id)
            if suite_child_needs_worker(ctype, execution_queue):
                remote_case_ids.add(case_id)

    device_matrix = raw_config.get("device_matrix")
    if isinstance(device_matrix, list) and device_matrix and android_case_ids and fixture_error is None:
        from app.services.device_leases import expand_case_items_for_device_matrix
        from app.services.device_resolution import DeviceResolutionError, extract_device_id, resolve_device_async

        normalized_matrix: list[dict] = []
        require_claimed = bool(settings.ANDROID_MULTI_NODE_ENABLED)
        for dev_entry in device_matrix:
            if isinstance(dev_entry, int) and not isinstance(dev_entry, bool):
                normalized_matrix.append({"device_id": dev_entry})
                continue
            if isinstance(dev_entry, str) and dev_entry.strip():
                if hasattr(db, "execute"):
                    try:
                        resolved_dev = await resolve_device_async(
                            db,
                            serial=dev_entry.strip(),
                            require_claimed=require_claimed,
                        )
                        normalized_matrix.append(
                            {"device_id": int(resolved_dev.id), "device_serial": resolved_dev.serial}
                        )
                    except DeviceResolutionError as exc:
                        fixture_error = f"{exc.code}: {exc.message}"
                        break
                else:
                    normalized_matrix.append({"device_serial": dev_entry.strip()})
                continue
            if isinstance(dev_entry, dict):
                entry_id = extract_device_id(dev_entry)
                entry_serial = str(dev_entry.get("device_serial") or dev_entry.get("serial") or "").strip() or None
                if entry_id is not None:
                    normalized_matrix.append(
                        {"device_id": entry_id, **({"device_serial": entry_serial} if entry_serial else {})}
                    )
                elif entry_serial:
                    if hasattr(db, "execute"):
                        try:
                            resolved_dev = await resolve_device_async(
                                db,
                                serial=entry_serial,
                                require_claimed=require_claimed,
                            )
                            normalized_matrix.append(
                                {"device_id": int(resolved_dev.id), "device_serial": resolved_dev.serial}
                            )
                        except DeviceResolutionError as exc:
                            fixture_error = f"{exc.code}: {exc.message}"
                            break
                    else:
                        normalized_matrix.append({"device_serial": entry_serial})
        if fixture_error is None:
            case_items = expand_case_items_for_device_matrix(case_items, android_case_ids, normalized_matrix)
            total_cases = len(case_items)

    async def execute_case_on_db(case_db, item: dict) -> dict:
        case_id = item.get("case_id")
        if not case_id:
            return {"ignored": True}

        case = await case_db.get(TestCase, case_id)
        if reason := execution_block_reason(case):
            return {
                "case_id": case_id,
                "run_id": None,
                "status": "error",
                "error": reason,
            }

        extra_case_vars = {**fixture_context}
        if item.get("device_id"):
            extra_case_vars["device_id"] = item["device_id"]
        if item.get("device_serial"):
            extra_case_vars["device_serial"] = item["device_serial"]
        if case.id in remote_case_ids:
            return await execute_case_fn(case_db, suite_run, case, extra_case_vars, route_to_worker=True)
        return await execute_case_fn(case_db, suite_run, case, extra_case_vars)

    async def run_one(item: dict) -> dict:
        if await asyncio.to_thread(is_cancelled_fn, "suite", suite_run.id, suite_run.identity_token):
            return {"case_id": item.get("case_id"), "run_id": None, "status": "skipped", "error": "用户请求取消"}
        if suite_config["execution_mode"] == "parallel" and hasattr(db, "run_sync"):
            async with new_parallel_session_fn() as case_db:
                return await execute_case_on_db(case_db, item)
        return await execute_case_on_db(db, item)

    async def consume_result(result: dict) -> bool:
        if result.get("ignored"):
            return False
        case_run_results.append(result)
        status_str = result.get("status", "error")
        counts["total"] += 1
        if status_str == "cancelled" and result.get("suite_cancel_requested"):
            status_str = "skipped"
        counts[status_str if status_str in {"passed", "failed", "skipped"} else "error"] += 1
        return suite_run_should_stop(
            counts,
            total_cases,
            suite_config["fail_strategy"],
            suite_config["min_pass_rate"],
        )

    consumed_idx = 0
    if fixture_error:
        for fixture_index, item in enumerate(case_items):
            case_id = item.get("case_id")
            if case_id:
                status_value = "error" if fixture_index == 0 else "skipped"
                case_run_results.append(
                    {"case_id": case_id, "run_id": None, "status": status_value, "error": fixture_error}
                )
                counts["total"] += 1
                counts[status_value] += 1
    elif suite_config["execution_mode"] == "parallel":
        for start in range(0, total_cases, suite_config["max_workers"]):
            if await asyncio.to_thread(is_cancelled_fn, "suite", suite_run.id, suite_run.identity_token):
                break
            batch = case_items[start : start + suite_config["max_workers"]]
            for result in await asyncio.gather(*(run_one(item) for item in batch)):
                await consume_result(result)
            consumed_idx = min(total_cases, start + len(batch))
            if suite_run_should_stop(
                counts,
                total_cases,
                suite_config["fail_strategy"],
                suite_config["min_pass_rate"],
            ):
                break
    else:
        for item in case_items:
            if await asyncio.to_thread(is_cancelled_fn, "suite", suite_run.id, suite_run.identity_token):
                break
            should_stop = await consume_result(await run_one(item))
            consumed_idx += 1
            if should_stop:
                break

    skipped_items = [] if fixture_error else case_items[consumed_idx:]
    if skipped_items:
        stop_cancelled = await asyncio.to_thread(is_cancelled_fn, "suite", suite_run.id, suite_run.identity_token)
        stop_reason = "用户请求取消" if stop_cancelled else "已根据套件失败策略提前停止"
        for item in skipped_items:
            case_id = item.get("case_id")
            if not case_id:
                continue
            case_run_results.append(
                {
                    "case_id": case_id,
                    "run_id": None,
                    "status": "skipped",
                    "error": stop_reason,
                }
            )
            counts["total"] += 1
            counts["skipped"] += 1

    try:
        teardown_summary = await asyncio.to_thread(
            execute_api_hooks,
            fixtures.get("teardown") if isinstance(fixtures, dict) else None,
            fixture_context,
        )
    except ApiHookError as exc:
        fixture_error = f"Suite Fixture teardown 失败: {exc}"
        counts["error"] += 1

    await mark_flaky_fn(db, case_run_results)
    stopped = await asyncio.to_thread(is_cancelled_fn, "suite", suite_run.id, suite_run.identity_token)
    completion = await group_completion_state(db, suite_run, stopped)
    if completion == "superseded":
        return False
    if completion == "unverified":
        for item in case_run_results:
            if item.get("status") == "skipped" and item.get("error") == "用户请求取消":
                item["error"] = "执行归属无法确认"

    all_passed = counts["failed"] == 0 and counts["error"] == 0
    suite_run.status = SuiteRunStatus.passed if all_passed else SuiteRunStatus.failed
    if completion == "unverified":
        suite_run.status = SuiteRunStatus.error
        suite_run.error_message = "套件执行归属无法确认，后续用例未继续执行"
    elif completion == "cancelled" and all_passed:
        suite_run.status = SuiteRunStatus.cancelled
        suite_run.error_message = "用户取消了套件执行"
    elif all_passed and not counts["passed"]:
        suite_run.status = SuiteRunStatus.error
        suite_run.error_message = "套件没有实际执行的用例"
    elif not all_passed and not getattr(suite_run, "error_message", None):
        first_failure = next(
            (
                item
                for item in case_run_results
                if item.get("status") in {"failed", "error", "cancelled"}
                and not item.get("suite_cancel_requested")
                and (item.get("error") or item.get("error_message"))
            ),
            None,
        )
        if fixture_error:
            suite_run.error_message = fixture_error[:500]
        elif first_failure:
            err_msg = str(first_failure.get("error") or first_failure.get("error_message"))
            case_label = first_failure.get("case_name") or f"用例 #{first_failure.get('case_id')}"
            suite_run.error_message = f"{case_label}: {err_msg}"[:500]
    suite_run.case_run_ids = case_run_results
    suite_run.result_summary = {
        **counts,
        **suite_config,
        "fixtures": {
            "setup": setup_summary,
            "teardown": teardown_summary,
            "status": "failed" if fixture_error else "passed",
            "error": fixture_error,
        },
    }
    return True


async def execute_suite_inline(
    db,
    suite_run,
    suite,
    extra_vars,
    *,
    execution_queue: str = "default",
    run_case_task=None,
    execute_case_fn=None,
    execute_suite_cases_fn=None,
    mark_flaky_fn=None,
    is_cancelled_fn=None,
    record_outcome_fn=None,
):
    """内联执行套件（在 plan 上下文中直接调用，避免嵌套 Celery 任务）"""
    import time
    from sqlalchemy import update
    from app.models.suite import SuiteRunStatus

    if is_cancelled_fn is None:
        is_cancelled_fn = is_group_cancelled
    if execute_suite_cases_fn is None:
        execute_suite_cases_fn = execute_suite_cases
    if record_outcome_fn is None:
        record_outcome_fn = _record_run_outcome
    """内联执行套件（在 plan 上下文中直接调用，避免嵌套 Celery 任务）"""

    if await asyncio.to_thread(is_cancelled_fn, "suite", suite_run.id, suite_run.identity_token):
        completion = await group_completion_state(db, suite_run, True)
        if completion == "superseded":
            await db.rollback()
            return
        if completion == "cancelled":
            suite_run.status = SuiteRunStatus.cancelled
            suite_run.error_message = "用户取消了套件执行"
        else:
            suite_run.status = SuiteRunStatus.error
            suite_run.error_message = "套件执行归属无法确认"
        await db.commit()
        return

    claimed = await db.execute(
        update(type(suite_run))
        .where(
            type(suite_run).id == suite_run.id,
            type(suite_run).identity_token == suite_run.identity_token,
            type(suite_run).status == SuiteRunStatus.pending,
        )
        .values(status=SuiteRunStatus.running)
        .execution_options(synchronize_session=False)
    )
    if getattr(claimed, "rowcount", 0) != 1:
        await db.rollback()
        return
    await db.commit()
    await db.refresh(suite_run)

    total_start = time.monotonic()
    completed = await execute_suite_cases_fn(
        db,
        suite_run,
        suite,
        extra_vars,
        execution_queue=execution_queue,
        run_case_task=run_case_task,
        execute_case_fn=execute_case_fn,
        mark_flaky_fn=mark_flaky_fn,
        is_cancelled_fn=is_cancelled_fn,
    )
    if completed is False:
        await db.rollback()
        return
    suite_run.duration_ms = int((time.monotonic() - total_start) * 1000)
    await db.commit()
    record_outcome_fn("suite", suite_run.status)


# Backward-compatibility aliases
_normalize_suite_config = normalize_suite_config
_suite_run_should_stop = suite_run_should_stop
_create_case_run = create_case_run
_execute_case_run = execute_case_run
_mark_flaky_case_results = mark_flaky_case_results
_execute_suite_cases = execute_suite_cases
_execute_suite_inline = execute_suite_inline
