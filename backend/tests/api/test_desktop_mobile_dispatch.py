"""Android 直连的派发、实际网关循环、回传及落库，用记录器代替 ADB。"""

import asyncio

import httpx
import pytest
from sqlalchemy import select

from app.models.case import CaseType, RunStatus, StepResult, TestCase, TestRun
from app.models.desktop_client import ClientDispatchJob
from app.models.execution_dispatch import ExecutionDispatch
from app.models.dataset import TestDataset, TestDatasetVersion
from app.models.ios import IosDevice, IosDeviceStatus
from tests.desktop_case_env import queued_env_fixture as queued_env_fixture
from atp_device_engine import lowcode_runner
from desktop.gateway.config import GatewayConfig
from desktop.gateway.dispatcher import DesktopDispatchWorker
from desktop.gateway.sync import DesktopDeviceSyncService
from tests.desktop_case_env import SyncBridge, desktop_env_fixture as desktop_env_fixture

CLIENT = "mobile-test"
SERIAL = "EMU-TEST"


async def _register(client, env, **config):
    response = await client.post(
        "/api/v1/client-devices/register",
        json=dict(
            client_id=CLIENT,
            machine_name="TEST",
            platform="windows",
            capabilities=["android"],
            devices=[dict(serial=SERIAL, status="online", model="Pixel")],
        ),
    )
    response.raise_for_status()
    device_id = response.json()["devices"][0]["id"]
    async with env["sessions"]() as db:
        case = await db.get(TestCase, env["web_case"].id)
        case.case_type = CaseType.android
        case.config = {
            "steps": [{"action": "input", "name": text, "params": {"text": text}} for text in ("FIRST", "SECOND")],
            "device_id": device_id,
            **config,
        }
        await db.commit()
    return device_id


def _gateway(env, tmp_path, monkeypatch, calls):
    class Recorder:
        adb_binary = None

        def run(self, *args, **kwargs):
            calls.append(args)
            return "OK"

    cfg = GatewayConfig(
        client_id=CLIENT,
        machine_name="TEST",
        platform="windows",
        server_url="http://test",
        outbox_db_path=tmp_path / "mobile-wal.db",
    )
    svc = DesktopDeviceSyncService(cfg, driver=Recorder(), remote_transport=httpx.ASGITransport(app=env["app"]))
    svc._auth_header = "Bearer test"
    monkeypatch.setattr(lowcode_runner, "capture_screenshot", lambda *_args, **_kwargs: None)
    worker = DesktopDispatchWorker(svc)
    bridge = SyncBridge(env["app"])
    worker._build_sync_httpx_client = lambda timeout=20: httpx.Client(
        base_url="http://test",
        timeout=timeout,
        transport=bridge,
    )
    return worker


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "config,extra,expected",
    [
        ({"apk_id": 2}, {}, "APK"),
        ({"apk_object_name": "x.apk"}, {}, "APK"),
        ({"install_apk": True}, {}, "APK"),
        ({"start_step_index": 2}, {}, "start_step_index"),
        ({}, {"start_step_index": -1}, "start_step_index"),
        ({}, {"start_step_index": True}, "start_step_index"),
        ({}, {"start_step_index": 0.5}, "start_step_index"),
        ({}, {"start_step_index": "abc"}, "start_step_index"),
    ],
)
async def test_unsupported_preconditions_do_not_publish(web_dispatch_env, config, extra, expected):
    env = web_dispatch_env
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test") as client:
        await _register(client, env, **config)
        response = await client.post(f"/api/v1/cases/{env['web_case'].id}/run", json={"extra_vars": extra})
        assert response.status_code == 409, response.text
        assert expected in response.json()["detail"]
    async with env["sessions"]() as db:
        for model in (TestRun, ClientDispatchJob, ExecutionDispatch):
            assert await db.scalar(select(model.id)) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "config,extra",
    [
        ({}, {"start_step_index": 1}),
        ({"start_step_index": 1}, {}),
        ({"start_step_index": 0}, {"start_step_index": "1"}),
    ],
)
async def test_resume_skips_earlier_steps_without_changing_indices(
    web_dispatch_env, tmp_path, monkeypatch, config, extra
):
    env = web_dispatch_env
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test") as client:
        await _register(client, env, **config)
        response = await client.post(f"/api/v1/cases/{env['web_case'].id}/run", json={"extra_vars": extra})
        assert response.status_code == 202, response.text
        rid = response.json()["id"]
    calls = []
    worker = _gateway(env, tmp_path, monkeypatch, calls)
    job = await asyncio.to_thread(worker._build_protocol_client().claim_job, ["case_run"])
    result = await asyncio.to_thread(worker._execute_claimed_job_sync, job)
    assert result["status"] == "passed"
    assert [cmd[-1] for cmd in calls] == ["SECOND"]
    async with env["sessions"]() as db:
        run = await db.get(TestRun, rid)
        steps = list(
            (await db.scalars(select(StepResult).where(StepResult.run_id == rid).order_by(StepResult.step_index)))
        )
        assert run.status == RunStatus.passed
        assert [(step.step_index, step.status) for step in steps] == [(0, RunStatus.skipped), (1, RunStatus.passed)]
        assert "续跑" in steps[0].error_message


@pytest.mark.asyncio
async def test_old_job_with_apk_is_refused_even_if_queued_before_upgrade(web_dispatch_env, tmp_path, monkeypatch):
    env = web_dispatch_env
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test") as client:
        await _register(client, env)
        response = await client.post(f"/api/v1/cases/{env['web_case'].id}/run", json={})
        response.raise_for_status()
    calls = []
    worker = _gateway(env, tmp_path, monkeypatch, calls)
    job = await asyncio.to_thread(worker._build_protocol_client().claim_job, ["case_run"])
    job["payload"]["config"]["apk_id"] = 8
    result = await asyncio.to_thread(worker._execute_claimed_job_sync, job)
    assert not calls and result["status"] in {"failed", "error"}
    async with env["sessions"]() as db:
        run = await db.get(TestRun, response.json()["id"])
        assert "APK" in run.error_message


async def _stage_rows(env, *, ios=False, pinned=False, rows=None, prepare=None):
    rows = rows if rows is not None else [{"ITEM": "A"}, {"ITEM": "B", "device_id": 999, "_target_client_id": "other"}]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test") as client:
        device_id = await _register(client, env)
        async with env["sessions"].begin() as db:
            cid = env["web_case"].id
            case = await db.get(TestCase, cid)
            ds = TestDataset(
                name="items",
                project_id=env["project"].id,
                creator_id=env["owner"].id,
                rows=[{"ITEM": "CHANGED"}] if pinned else rows,
            )
            db.add(ds)
            await db.flush()
            case.dataset_id = ds.id
            if pinned:
                case.dataset_version = 3
                db.add(TestDatasetVersion(dataset_id=ds.id, version=3, rows=rows))
            target = {"device_id": device_id}
            if ios:
                device = IosDevice(
                    udid="TEST-IOS",
                    status=IosDeviceStatus.online,
                    appium_server_url=f"client://{CLIENT}",
                    wda_local_port=8101,
                )
                db.add(device)
                await db.flush()
                case.case_type = CaseType.ios
                target = {"ios_device_id": device.id}
            case.config = {
                **target,
                "steps": [{"action": "input", "params": {"text": "{{prefix}}-{{ITEM}}"}}],
                "dataset_prepare_actions": prepare
                if prepare is not None
                else [{"action": "set_variable", "variable": "prefix", "value": "order"}],
                "dataset_redact_fields": ["ITEM"],
            }
        trigger = await client.post(f"/api/v1/cases/{cid}/run", json={})
        assert trigger.status_code == 202, trigger.text
        rid = trigger.json()["id"]
    async with env["sessions"]() as db:
        assert await db.scalar(select(ClientDispatchJob.id)) is None
        assert await db.scalar(select(ExecutionDispatch.queue).where(ExecutionDispatch.run_id == rid)) == "default"
    return rid


async def _wait_for_row(env, rid, index, processing):
    for _ in range(120):
        async with env["sessions"]() as db:
            job = await db.scalar(
                select(ClientDispatchJob)
                .join(TestRun, TestRun.id == ClientDispatchJob.target_run_id)
                .where(
                    TestRun.parent_run_id == rid, TestRun.iteration_index == index, ClientDispatchJob.status == "queued"
                )
            )
            if job:
                return job
            if processing.done():
                await processing
                parent = await db.get(TestRun, rid)
                pytest.fail(f"父任务提前结束 {parent.status} {parent.error_message} {parent.result_summary}")
        await asyncio.sleep(0.05)
    pytest.fail("桌面行任务未生成")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "ios,pinned,items", [(False, False, ["A", "B"]), (False, True, [123]), (True, True, ["A", "B"])]
)
async def test_each_mobile_row_uses_one_bound_device_and_real_gateway(
    queued_env, tmp_path, monkeypatch, ios, pinned, items
):
    from app.core.config import settings
    from app.services import dataset_preparation

    env = queued_env
    monkeypatch.setattr(settings, "SUITE_CHILD_TASK_TIMEOUT_SECONDS", 8)
    prepare_calls = []
    prepare = dataset_preparation.execute_dataset_preparation

    async def counted(*args):
        prepare_calls.append(1)
        return await prepare(*args)

    monkeypatch.setattr(dataset_preparation, "execute_dataset_preparation", counted)
    rows = [{"ITEM": v, "_target_client_id": "not-the-owner", "device_id": 999, "start_step_index": 42} for v in items]
    rid = await _stage_rows(env, ios=ios, pinned=pinned, rows=rows)
    calls = []
    worker = _gateway(env, tmp_path, monkeypatch, calls)

    class Wda:
        def send_keys(self, value):
            calls.append(("TEST-IOS", value))

        def delete_session(self):
            pass

    def factory(udid, port):
        assert (udid, port) == ("TEST-IOS", 8101)
        return Wda()

    worker.wda_client_factory = factory
    proto = worker._build_protocol_client()
    processing = asyncio.create_task(env["consume"](rid))
    try:
        for idx, item in enumerate(items):
            record = await _wait_for_row(env, rid, idx, processing)
            assert record.target_client_id == CLIENT
            assert record.device_serial == ("TEST-IOS" if ios else SERIAL)
            assert "extra_vars" not in record.payload_json
            claimed = await asyncio.to_thread(proto.claim_job, ["ios_case_run" if ios else "case_run"])
            assert claimed and claimed["id"] == record.id
            assert claimed["payload"]["extra_vars"]["ITEM"] == item
            result = await asyncio.to_thread(worker._execute_claimed_job_sync, claimed)
            assert result["status"] == "passed"
    finally:
        await asyncio.wait_for(processing, timeout=23)
    assert [cmd[-1] for cmd in calls] == [f"order-{v}" for v in items]
    assert prepare_calls == [1]
    async with env["sessions"]() as db:
        parent = await db.get(TestRun, rid)
        children = (
            await db.scalars(select(TestRun).where(TestRun.parent_run_id == rid).order_by(TestRun.iteration_index))
        ).all()
        assert [c.status for c in children] == [RunStatus.passed] * len(items)
        assert all(c.iteration_data["ITEM"] == "***" and c.result_summary["client_id"] == CLIENT for c in children)
        assert len((await db.scalars(select(StepResult))).all()) == len(items)
        assert parent.status == RunStatus.passed
        assert parent.result_summary["iteration_passed"] == parent.result_summary["iteration_total"] == len(items)
        assert parent.result_summary["dataset_preparation"]["action_count"] == 1
        assert len((await db.scalars(select(ExecutionDispatch))).all()) == 1
        assert len((await db.scalars(select(ClientDispatchJob))).all()) == len(items)


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", [False, True])
async def test_mobile_empty_or_invalid_preparation_stops_without_device_action(queued_env, empty):
    env = queued_env
    rid = await _stage_rows(env, rows=[] if empty else [{"ITEM": "A"}], prepare=[] if empty else [{"action": "bad"}])
    await env["consume"](rid)
    async with env["sessions"]() as db:
        parent = await db.get(TestRun, rid)
        assert parent.status == RunStatus.error and parent.error_message
        assert await db.scalar(select(ClientDispatchJob.id)) is None
        assert await db.scalar(select(TestRun.id).where(TestRun.parent_run_id == rid)) is None


@pytest.mark.asyncio
async def test_cancel_last_mobile_row_closes_queued_job_and_parent(queued_env, monkeypatch):
    from app.api.v1.cases import runs
    from app.core.config import settings

    env = queued_env
    flags = set()
    monkeypatch.setattr(settings, "SUITE_CHILD_TASK_TIMEOUT_SECONDS", 4)
    monkeypatch.setattr(runs, "request_cancel", flags.add)
    monkeypatch.setattr(env["tasks"], "is_cancel_requested", flags.__contains__)
    rid = await _stage_rows(env, rows=[{"ITEM": "A"}])
    processing = asyncio.create_task(env["consume"](rid))
    try:
        job = await _wait_for_row(env, rid, 0, processing)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env["app"]), base_url="http://test") as c:
            stopped = await c.post(f"/api/v1/runs/{rid}/stop")
            assert stopped.status_code == 200, stopped.text
    finally:
        await asyncio.wait_for(processing, timeout=10)
    async with env["sessions"]() as db:
        assert (await db.get(ClientDispatchJob, job.id)).status == "cancelled"
        assert (await db.get(TestRun, job.target_run_id)).status == RunStatus.cancelled
        parent = await db.get(TestRun, rid)
        assert parent.status == RunStatus.cancelled and not parent.result_summary["iteration_error"]
