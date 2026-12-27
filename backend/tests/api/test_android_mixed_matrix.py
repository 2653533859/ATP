"""真实矩阵路由与桌面任务表。独立 Worker 和本地 ADB 用独立会话回填结果。"""

import asyncio
from unittest.mock import Mock

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.case import CaseType, RunStatus, TestCase, TestRun
from app.models.desktop_client import ClientDispatchJob
from app.models.device import Device, DeviceStatus
from app.services import android_worker_registry, execution_routing, web_run_control
from app.services.case_execution_binding import bind_case_execution
from app.worker.executors import android_device_matrix as matrix
from tests.desktop_case_env import desktop_env_fixture as desktop_env_fixture

CLIENT = "matrix-client"


async def _finish(client, job):
    assert job["job_type"] == "case_run" and job["device_serial"] == "PHONE"
    rid = job["target_run_id"]
    recorded = await client.post(
        f"/api/v1/client-runs/{rid}/steps",
        json={
            "client_id": CLIENT,
            "idempotency_key": "step",
            "steps": [{"step_index": 0, "name": "wait", "status": "passed"}],
        },
    )
    recorded.raise_for_status()
    finished = await client.post(
        f"/api/v1/client-runs/{rid}/finish",
        json={
            "client_id": CLIENT,
            "dispatch_job_id": job["id"],
            "lease_token": job["lease_token"],
            "idempotency_key": "finish",
            "status": "passed",
        },
    )
    finished.raise_for_status()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "multi,kinds,mode",
    [
        (True, ["worker"], "execute"),
        (True, ["worker"], "timeout"),
        (True, ["client"], "execute"),
        (True, ["client", "worker"], "execute"),
        (False, ["local", "client"], "execute"),
        (True, ["client"], "cancel"),
        (True, ["client"], "timeout"),
        (True, ["client", "worker"], "apk"),
    ],
)
async def test_matrix_uses_the_owner_and_exactly_one_transport(web_dispatch_env, monkeypatch, multi, kinds, mode):
    env = web_dispatch_env
    queues, local, signals, completed, consumers = [], [], [], [], []
    cancel = asyncio.Event()
    monkeypatch.setattr(settings, "ANDROID_MULTI_NODE_ENABLED", multi)
    monkeypatch.setattr(settings, "SUITE_CHILD_TASK_TIMEOUT_SECONDS", 1 if mode == "timeout" else 3)
    monkeypatch.setattr(matrix, "is_cancel_requested", lambda rid: cancel.is_set())
    monkeypatch.setattr(web_run_control, "request_cancel", signals.append)

    async def registry(worker):
        assert worker == "lab"
        return {"instance_generation": 4}

    async def set_passed(rid):
        async with env["sessions"].begin() as db:
            (await db.get(TestRun, rid)).status = RunStatus.passed

    def submit(task, rid, variables, trace_id, case_type, *, queue_override):
        queues.append((queue_override, rid, variables))
        if mode != "timeout":
            consumers.append(asyncio.create_task(set_passed(rid)))

    async def local_run(**kw):
        local.append(kw["child_id"])
        await set_passed(kw["child_id"])
        return {"run_id": kw["child_id"], "index": kw["index"], "status": "passed"}

    async def publish(rid, event):
        if event["type"] == "completed":
            completed.append(event["status"])

    monkeypatch.setattr(android_worker_registry, "get_android_worker", registry)
    monkeypatch.setattr(execution_routing, "enqueue_case_run", submit)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test") as c:
        registered = await c.post(
            "/api/v1/client-devices/register",
            json={
                "client_id": CLIENT,
                "machine_name": "test",
                "platform": "windows",
                "capabilities": ["android"],
                "devices": [{"serial": "PHONE", "model": "Pixel", "status": "online"}],
            },
        )
        registered.raise_for_status()
        phone_id = registered.json()["devices"][0]["id"]
        async with env["sessions"]() as db:
            worker = Device(worker_id="lab", serial="SERVER", status=DeviceStatus.online)
            db.add(worker)
            await db.flush()
            case = await db.get(TestCase, env["web_case"].id)
            case.case_type = CaseType.android
            case.config = {
                "steps": [{"action": "wait", "params": {"ms": 1}}],
                "device_matrix": [{"device_id": phone_id if k == "client" else worker.id} for k in kinds],
                **({"install_apk": True} if mode == "apk" else {}),
            }
            parent = TestRun(case_id=case.id, status=RunStatus.running, triggered_by=env["owner"].id)
            await bind_case_execution(db, parent, case, env["project"].id)
            db.add(parent)
            await db.commit()
            processing = asyncio.create_task(
                matrix.run_device_matrix(db, parent, case, {}, run_variant=local_run, publish=publish)
            )
            try:
                if "client" in kinds and mode in ("execute", "cancel"):
                    for _ in range(80):
                        async with env["sessions"]() as other:
                            jobid = await other.scalar(select(ClientDispatchJob.id))
                        if jobid or processing.done():
                            break
                        await asyncio.sleep(0.03)
                    if jobid:
                        if mode == "cancel":
                            cancel.set()
                        else:
                            claim = await c.post("/api/v1/client-dispatch/claim", json={"client_id": CLIENT})
                            claim.raise_for_status()
                            assert claim.json()["payload"]["extra_vars"]["_device_matrix_variant"] is True
                            await _finish(c, claim.json())
            finally:
                await asyncio.wait_for(processing, timeout=7)
                await asyncio.gather(*consumers)
            children = (
                await db.scalars(
                    select(TestRun)
                    .where(TestRun.parent_run_id == parent.id)
                    .order_by(TestRun.iteration_index)
                    .execution_options(populate_existing=True)
                )
            ).all()
            jobs = (await db.scalars(select(ClientDispatchJob).execution_options(populate_existing=True))).all()
            assert not any(q.startswith("client:") for q, _, _ in queues)
            if mode == "apk":
                assert not children and not jobs and not queues and not local
                assert parent.status == RunStatus.error and "APK" in parent.error_message
                return
            assert len(jobs) == kinds.count("client") and len(children) == len(kinds)
            assert len(local) == kinds.count("local")
            assert [q for q, _, _ in queues] == ["android.lab"] * kinds.count("worker")
            assert [r["run_id"] for r in parent.result_summary["device_matrix_results"]] == [
                child.id for child in children
            ]
            if queues:
                assert queues[0][2]["_expected_generation"] == 4 and queues[0][2]["device_serial"] == "SERVER"
            if jobs:
                assert jobs[0].target_run_id == children[kinds.index("client")].id
                assert jobs[0].target_client_id == CLIENT and jobs[0].device_id == phone_id
            if mode in ("timeout", "cancel"):
                if "client" in kinds:
                    assert jobs[0].status == "cancelled" and jobs[0].cancel_requested
                assert parent.status == (RunStatus.failed if mode == "timeout" else RunStatus.cancelled)
                assert children[0].status == (RunStatus.error if mode == "timeout" else RunStatus.cancelled)
            else:
                assert parent.status == RunStatus.passed and all(child.status == RunStatus.passed for child in children)
            if mode == "timeout" and "worker" in kinds:
                assert signals == [children[0].id]
                assert children[0].status == RunStatus.error and parent.status == RunStatus.failed
                assert children[0].result_summary["stop_signal"] == "requested"
            else:
                assert not signals
            assert completed == [parent.status.value]


def test_client_address_cannot_be_published_to_celery():
    task = Mock()
    with pytest.raises(ValueError, match="client"):
        execution_routing.enqueue_case_run(task, 1, {}, None, CaseType.android, queue_override="client:desktop")
    task.apply_async.assert_not_called()
    task.delay.assert_not_called()
