"""Desktop long-poll dispatch worker, collaborative cancel coordinator, and WAL-backed runner."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
import logging
import threading
from typing import Any, Callable, Iterator

import httpx

from atp_device_engine import (
    DEFAULT_LEASE_TTL_SECONDS,
    DesktopProtocolClient,
    IosWdaClient,
    LocalWalHttpSink,
    LocalWebUnavailableError,
    RunSummary,
    execute_fluency_test,
    execute_ios_lowcode_case,
    execute_lowcode_case,
    execute_perf_test,
    execute_stability_test,
    execute_startup_test,
    execute_web_lowcode_case,
)
from atp_device_engine.sink import ScheduledRunAlreadyClaimed
from atp_device_engine.step_screenshot import screenshot_address
from desktop.gateway.sync import DesktopDeviceSyncService, _NoOpCookieJar

logger = logging.getLogger(__name__)


async def run_worker_thread[T](operation: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Keep the gateway lock and WAL alive until an already started thread exits."""
    task = asyncio.create_task(asyncio.to_thread(operation, *args, **kwargs))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task, return_exceptions=True)
        raise


class DesktopDispatchWorker:
    """Claims queued Android jobs from central server and executes them locally over USB."""

    def __init__(
        self,
        sync_service: DesktopDeviceSyncService,
        *,
        custom_step_executor: Callable[[str, str, dict[str, Any]], dict[str, Any]] | None = None,
        wda_client_factory: Callable[[str, int], IosWdaClient] | None = None,
        web_playwright_factory: Callable[[], Any] | None = None,
        progress_interval_sec: float = 5.0,
        long_poll_timeout_sec: float = 15.0,
    ) -> None:
        self.sync_service = sync_service
        self.custom_step_executor = custom_step_executor
        self.wda_client_factory = wda_client_factory
        self.web_playwright_factory = web_playwright_factory
        self.progress_interval_sec = max(0.2, float(progress_interval_sec))
        self.long_poll_timeout_sec = max(0.5, min(float(long_poll_timeout_sec), 25.0))

        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._sync_client_lock = threading.Lock()
        self._thread_local = threading.local()
        self._all_sync_clients: list[httpx.Client] = []
        self._sync_client_refs: dict[int, int] = {}
        self._retired_sync_clients: dict[int, httpx.Client] = {}
        self.active_job_id: int | None = None
        self.active_device_serial: str | None = None
        self._active_cancel_event: threading.Event | None = None
        self._shutdown = threading.Event()

    def request_shutdown(self) -> None:
        self._shutdown.set()
        with self._lock:
            if self._active_cancel_event is not None:
                self._active_cancel_event.set()

    def trigger_cancel(self, job_ids: list[int] | set[int]) -> bool:
        """Signal immediate collaborative cancellation if any matching job is running locally."""
        if not job_ids:
            return False
        with self._lock:
            if (
                self.active_job_id is not None
                and self.active_job_id in job_ids
                and self._active_cancel_event is not None
            ):
                self._active_cancel_event.set()
                return True
        return False

    def _build_sync_httpx_client(self, *, timeout: float = 20.0) -> httpx.Client:
        kwargs: dict[str, Any] = {
            "base_url": self.sync_service.config.server_url,
            "timeout": timeout,
            "follow_redirects": False,
            "trust_env": self.sync_service._trust_env(),
            "cookies": _NoOpCookieJar(),
            "limits": httpx.Limits(max_connections=16, max_keepalive_connections=8, keepalive_expiry=60.0),
        }
        if self.sync_service.remote_transport is not None:
            kwargs["transport"] = self.sync_service.remote_transport
        return httpx.Client(**kwargs)

    @contextmanager
    def _acquire_sync_httpx_client(self, *, timeout: float = 20.0) -> Iterator[httpx.Client]:
        if "_build_sync_httpx_client" in self.__dict__:
            with self._build_sync_httpx_client(timeout=timeout) as custom_client:
                yield custom_client
            return
        target_url = (self.sync_service.config.server_url or "").strip().rstrip("/")
        old_to_close: httpx.Client | None = None
        with self._sync_client_lock:
            client: httpx.Client | None = getattr(self._thread_local, "client", None)
            base_url: str = getattr(self._thread_local, "base_url", "")
            need_rebuild = client is None or client.is_closed or base_url != target_url
        new_client: httpx.Client | None = None
        if need_rebuild:
            new_client = self._build_sync_httpx_client(timeout=float(timeout))
        with self._sync_client_lock:
            current_client: httpx.Client | None = getattr(self._thread_local, "client", None)
            current_base: str = getattr(self._thread_local, "base_url", "")
            if new_client is not None:
                if current_client is not None and not current_client.is_closed:
                    self._all_sync_clients = [
                        c for c in self._all_sync_clients if c is not current_client and not c.is_closed
                    ]
                    if self._sync_client_refs.get(id(current_client), 0) > 0:
                        self._retired_sync_clients[id(current_client)] = current_client
                    else:
                        old_to_close = current_client
                client = new_client
                self._thread_local.client = client
                self._thread_local.base_url = target_url
                self._all_sync_clients = [c for c in self._all_sync_clients if not c.is_closed]
                self._all_sync_clients.append(client)
            elif current_client is None or current_client.is_closed or current_base != target_url:
                # Re-build under rare concurrent close() race between fast check and lock acquisition
                client = self._build_sync_httpx_client(timeout=float(timeout))
                self._thread_local.client = client
                self._thread_local.base_url = target_url
                self._all_sync_clients = [c for c in self._all_sync_clients if not c.is_closed]
                self._all_sync_clients.append(client)
            else:
                client = current_client
            cid = id(client)
            self._sync_client_refs[cid] = self._sync_client_refs.get(cid, 0) + 1
        if old_to_close is not None:
            try:
                old_to_close.close()
            except Exception:
                pass
        try:
            yield client
        finally:
            retired_to_close: httpx.Client | None = None
            with self._sync_client_lock:
                remaining = self._sync_client_refs.get(cid, 1) - 1
                if remaining <= 0:
                    self._sync_client_refs.pop(cid, None)
                    retired = self._retired_sync_clients.pop(cid, None)
                    if retired is not None and not retired.is_closed:
                        retired_to_close = retired
                else:
                    self._sync_client_refs[cid] = remaining
            if retired_to_close is not None:
                try:
                    retired_to_close.close()
                except Exception:
                    pass

    def _close_thread_local_sync_client(self) -> None:
        client: httpx.Client | None = getattr(self._thread_local, "client", None)
        self._thread_local.client = None
        self._thread_local.base_url = ""
        if client is None:
            return
        client_to_close: httpx.Client | None = None
        cid = id(client)
        with self._sync_client_lock:
            self._all_sync_clients = [c for c in self._all_sync_clients if c is not client and not c.is_closed]
            if not client.is_closed:
                if self._sync_client_refs.get(cid, 0) > 0:
                    self._retired_sync_clients[cid] = client
                else:
                    client_to_close = client
        if client_to_close is not None:
            try:
                client_to_close.close()
            except Exception:
                pass

    def close(self) -> None:
        clients_to_close: list[httpx.Client] = []
        with self._sync_client_lock:
            clients = self._all_sync_clients
            self._all_sync_clients = []
            for client in clients:
                if client.is_closed:
                    continue
                if self._sync_client_refs.get(id(client), 0) > 0:
                    self._retired_sync_clients[id(client)] = client
                else:
                    clients_to_close.append(client)
        for client in clients_to_close:
            try:
                client.close()
            except Exception:
                pass
        self._thread_local.client = None
        self._thread_local.base_url = ""

    def _request_fn(self, scope: str | None = None, *, default_timeout: float = 20.0) -> Callable[..., Any]:
        def _do_request(
            method: str,
            path: str,
            *,
            json_body: dict[str, Any] | None = None,
            params: dict[str, Any] | None = None,
            data: dict[str, Any] | None = None,
            files: dict[str, Any] | None = None,
        ) -> Any:
            api_path = path if path.startswith("/api/v1") else f"/api/v1{path}"
            req_timeout = 60.0 if files else default_timeout
            with self._acquire_sync_httpx_client(timeout=req_timeout) as client:
                context = self.sync_service.registration_context()
                server, _, headers = context
                if scope and (
                    scope != self.sync_service.scope_for(context) or server != str(client.base_url).rstrip("/")
                ):
                    raise httpx.HTTPStatusError(
                        "Desktop account changed during delivery",
                        request=client.build_request(method, api_path),
                        response=httpx.Response(401),
                    )
                resp = client.request(
                    method,
                    api_path,
                    json=json_body,
                    params=params,
                    data=data,
                    files=files,
                    headers=headers,
                    timeout=req_timeout,
                )
                if resp.status_code == 401:
                    self.sync_service.invalidate_registration(context)
                resp.raise_for_status()
                if not resp.content:
                    return {}
                parsed = resp.json()
                if parsed is None:
                    return None
                return parsed if isinstance(parsed, (dict, list)) else {}

        return _do_request

    def _build_protocol_client(
        self, scope: str | None = None, *, default_timeout: float = 20.0
    ) -> DesktopProtocolClient:
        return DesktopProtocolClient(
            self.sync_service.config.client_id,
            self._request_fn(scope, default_timeout=default_timeout),
        )

    def _upload_step_screenshot(self, run_id: int, step_index: int, png_bytes: bytes) -> str | None:
        headers = self.sync_service._remote_auth_headers()
        with self._acquire_sync_httpx_client(timeout=30.0) as client:
            resp = client.post(
                f"/api/v1/client-runs/{run_id}/steps/{step_index}/screenshot",
                data={"client_id": self.sync_service.config.client_id},
                files={"file": (f"step_{step_index}.png", png_bytes, "image/png")},
                headers=headers,
                timeout=30.0,
            )
            if not 200 <= resp.status_code < 300:
                return None
            payload = resp.json()
            return screenshot_address(payload.get("url")) if isinstance(payload, dict) else None

    def flush_outbox_due(self, *, dispatch_job_id: int | None = None, lease_token: str | None = None) -> int:
        if not self.sync_service.config.server_url or not self.sync_service._has_auth_credentials():
            return 0
        with self._flush_lock:
            scope = self.sync_service.outbox_scope
            if not scope:
                return 0
            proto = self._build_protocol_client(scope)
            sink = LocalWalHttpSink(
                self.sync_service.outbox,
                proto,
                dispatch_job_id=dispatch_job_id,
                lease_token=lease_token,
                scope=scope,
            )
            return sink.flush_due()

    def _run_special_executor_sync(
        self,
        *,
        job_type: str,
        task_type: str,
        serial: str,
        run_id: int,
        package: str,
        cfg: dict[str, Any],
        sink: LocalWalHttpSink,
        job_id: int | None,
        cancel_event: threading.Event,
    ) -> RunSummary:
        is_startup = (
            job_type == "startup"
            or str(cfg.get("test_mode") or "").lower() == "startup"
            or bool(cfg.get("startup_mode"))
            or int(cfg.get("startup_rounds") or 0) > 0
        )
        if is_startup:
            return execute_startup_test(
                self.sync_service.driver,
                serial,
                run_id=run_id,
                package=package,
                activity=cfg.get("activity"),
                startup_mode=str(cfg.get("startup_mode") or "cold"),
                rounds=int(cfg.get("startup_rounds") or cfg.get("rounds") or 5),
                wait_after_launch_sec=float(cfg.get("wait_after_launch_sec") or 1.5),
                enable_perfetto=bool(cfg.get("enable_perfetto", False)),
                sink=sink,
                job_id=job_id,
                cancel_check=cancel_event.is_set,
            )
        if job_type == "fluency" or task_type == "fluency":
            return execute_fluency_test(
                self.sync_service.driver,
                serial,
                run_id=run_id,
                package=package,
                activity=cfg.get("activity"),
                stages=list(cfg.get("stages") or []),
                enable_perfetto=bool(cfg.get("enable_perfetto", False)),
                perfetto_duration_seconds=int(cfg.get("perfetto_duration_seconds") or 12),
                sink=sink,
                job_id=job_id,
                cancel_check=cancel_event.is_set,
            )
        if job_type == "stability" or task_type == "stability":
            return execute_stability_test(
                self.sync_service.driver,
                serial,
                run_id=run_id,
                package=package,
                duration_seconds=float(cfg.get("duration_seconds") or 60),
                operation_interval_ms=int(cfg.get("operation_interval_ms") or 500),
                seed=int(cfg.get("monkey_seed") or cfg.get("seed") or 12345),
                engine=str(cfg.get("engine") or "monkey"),
                fastbot_jar_path=str(cfg.get("fastbot_jar_path") or "/sdcard/fastbot-thirdpart.jar"),
                capture_replay=bool(cfg.get("capture_replay", False)),
                sink=sink,
                job_id=job_id,
                cancel_check=cancel_event.is_set,
            )
        return execute_perf_test(
            self.sync_service.driver,
            serial,
            run_id=run_id,
            package=package,
            activity=cfg.get("activity"),
            duration_seconds=float(cfg.get("duration_seconds") or 60),
            interval_seconds=float(cfg.get("interval_seconds") or 5),
            collect_performance=bool(cfg.get("collect_performance", True)),
            collect_jank=bool(cfg.get("collect_jank", False)),
            collect_incidents=bool(cfg.get("collect_incidents", False) or cfg.get("capture_replay", False)),
            capture_replay=bool(cfg.get("capture_replay", False)),
            sink=sink,
            job_id=job_id,
            cancel_check=cancel_event.is_set,
        )

    def _execute_claimed_job_sync(self, job: dict[str, Any]) -> dict[str, Any]:
        scope = job.get("_scope", self.sync_service.outbox_scope)
        proto = self._build_protocol_client(scope)
        job_id = int(job["id"])
        job_type = str(job.get("job_type") or "case_run")
        lease_token = str(job.get("lease_token") or "")
        payload = dict(job.get("payload") or {})
        cfg = dict(payload.get("config") or {})
        steps = list(cfg.get("steps") or [])
        extra_vars = dict(payload.get("extra_vars") or {})

        device_serial = str(
            job.get("device_serial") or extra_vars.get("device_serial") or cfg.get("device_serial") or ""
        )
        device_id = job.get("device_id")
        project_id = int(job["project_id"])
        run_id = job.get("target_run_id") or payload.get("run_id")

        progress_stop = threading.Event()
        watcher: threading.Thread | None = None

        def _stop_progress() -> None:
            # Runners publish their finish *before* returning. Drain any in-flight
            # progress POST before the WAL, fallback or exception path can finish the job.
            progress_stop.set()
            if watcher is not None and watcher.is_alive():
                watcher.join(timeout=10.0)
                if watcher.is_alive():
                    logger.warning("Progress heartbeat thread for job %s did not exit within 10s", job_id)

        is_special = job_type in {"mobile_special", "startup", "fluency", "stability"}
        sink = LocalWalHttpSink(
            self.sync_service.outbox,
            proto,
            dispatch_job_id=job_id,
            lease_token=lease_token or None,
            sink_mode="special" if is_special else "case",
            scope=scope,
            before_finish=_stop_progress,
        )

        if not run_id:
            if is_special:
                local_id = self.sync_service.outbox.next_local_run_id()
                run_id = sink.create_special_run(
                    local_id,
                    int(payload.get("task_id") or 0),
                    device_id=int(device_id) if device_id is not None else None,
                    device_serial=device_serial or None,
                    idempotency_key=f"client-special-create:{job_id}",
                )
            else:
                created = proto.create_client_run(
                    project_id=project_id,
                    case_id=int(payload.get("case_id") or 0),
                    device_id=int(device_id) if device_id is not None else None,
                    device_serial=device_serial or None,
                    dispatch_job_id=job_id,
                    idempotency_key=f"client-run-create:{job_id}",
                )
                run_id = int(created["id"])
        else:
            run_id = int(run_id)

        cancel_event = threading.Event()
        if bool(job.get("cancel_requested")):
            cancel_event.set()
        with self._lock:
            self.active_job_id = job_id
            self.active_device_serial = device_serial or None
            self._active_cancel_event = cancel_event
            if self._shutdown.is_set():
                cancel_event.set()

        heartbeat_proto = self._build_protocol_client(scope, default_timeout=3.0)

        def _report_progress() -> None:
            try:
                res = heartbeat_proto.report_progress(
                    job_id,
                    lease_token=lease_token,
                    progress={"stage": "running", "run_id": run_id},
                    extend_lease_seconds=DEFAULT_LEASE_TTL_SECONDS,
                )
                if res.get("cancel_requested"):
                    cancel_event.set()
            except Exception:
                logger.debug("Progress heartbeat failed for desktop job %s", job_id, exc_info=True)

        def _progress_heartbeat() -> None:
            try:
                while not progress_stop.wait(timeout=self.progress_interval_sec):
                    _report_progress()
            finally:
                self._close_thread_local_sync_client()

        try:
            _report_progress()
            watcher = threading.Thread(target=_progress_heartbeat, daemon=True, name=f"DesktopJobWatch-{job_id}")
            watcher.start()

            if job_type == "web_case_run":
                try:
                    summary = execute_web_lowcode_case(
                        run_id=run_id,
                        steps=steps,
                        config=cfg,
                        sink=sink,
                        extra_vars=extra_vars,
                        cancel_check=cancel_event.is_set,
                        screenshot_uploader=lambda idx, raw: self._upload_step_screenshot(run_id, idx, raw),
                        browsers_path=self.sync_service.config.playwright_browsers_path,
                        playwright_factory=self.web_playwright_factory,
                    )
                except LocalWebUnavailableError as exc:
                    logger.warning(
                        "Local Web execution unavailable for job %s (run %s), switching back to server: %s",
                        job_id,
                        run_id,
                        exc,
                    )
                    _stop_progress()
                    fallback = proto.fallback_job_to_server(job_id, lease_token=lease_token, reason=str(exc))
                    status = "cancelled" if fallback.get("fallback_status") == "cancelled" else "fallback_to_server"
                    return {"claimed": True, "job_id": job_id, "run_id": run_id, "status": status}
            elif job_type == "ios_case_run":
                wda_port = int(
                    payload.get("wda_local_port")
                    or extra_vars.get("wda_local_port")
                    or self.sync_service.ios_wda_ports.get(device_serial, 8100)
                )
                wda_client = (
                    self.wda_client_factory(device_serial, wda_port)
                    if self.wda_client_factory is not None
                    else IosWdaClient(f"http://127.0.0.1:{wda_port}")
                )
                summary = execute_ios_lowcode_case(
                    wda_client,
                    udid=device_serial,
                    run_id=run_id,
                    steps=steps,
                    sink=sink,
                    extra_vars=extra_vars,
                    cancel_check=cancel_event.is_set,
                    screenshot_uploader=lambda idx, raw: self._upload_step_screenshot(run_id, idx, raw),
                )
            elif is_special:
                package = str(payload.get("app_package") or cfg.get("app_package") or "")
                task_type = str(payload.get("task_type") or "performance")
                summary = self._run_special_executor_sync(
                    job_type=job_type,
                    task_type=task_type,
                    serial=device_serial,
                    run_id=run_id,
                    package=package,
                    cfg=cfg,
                    sink=sink,
                    job_id=job_id,
                    cancel_event=cancel_event,
                )
            elif not device_serial:
                summary = RunSummary(
                    status="failed",
                    duration_ms=0,
                    error_message="缺少目标设备序列号，无法执行本地 Android 用例",
                    summary={
                        "device_serial": "",
                        "executed_steps": 0,
                        "total_steps": len(steps),
                        "execution_mode": "desktop_usb_local",
                    },
                    idempotency_key=f"client-finish:{run_id}:failed",
                )
                sink.on_finish(run_id, summary)
            elif not steps:
                summary = RunSummary(
                    status="failed",
                    duration_ms=0,
                    error_message="用例未包含可执行的低代码步骤",
                    summary={
                        "device_serial": device_serial,
                        "executed_steps": 0,
                        "total_steps": 0,
                        "execution_mode": "desktop_usb_local",
                    },
                    idempotency_key=f"client-finish:{run_id}:failed",
                )
                sink.on_finish(run_id, summary)
            else:
                step_executor = self.custom_step_executor
                if cfg.get("strict_replay"):
                    from desktop.gateway.agent import strict_executor

                    package = str(cfg.get("app_package") or cfg.get("package_name") or "")
                    step_executor = strict_executor(self.sync_service.driver, device_serial, package, cancel_event)
                    steps = [dict(step, retry_count=0) for step in steps]
                summary = execute_lowcode_case(
                    self.sync_service.driver,
                    serial=device_serial,
                    run_id=run_id,
                    steps=steps,
                    sink=sink,
                    extra_vars=extra_vars,
                    cancel_check=cancel_event.is_set,
                    screenshot_uploader=lambda idx, raw: self._upload_step_screenshot(run_id, idx, raw),
                    custom_step_executor=step_executor,
                    config=cfg,
                )
            return {"claimed": True, "job_id": job_id, "run_id": run_id, "status": summary.status}
        except Exception as exc:
            logger.exception("Desktop job %s (run %s) failed with unhandled error", job_id, run_id)
            err_msg = f"桌面端执行异常: {str(exc)[:500]}"
            fail_summary = RunSummary(
                status="failed",
                duration_ms=0,
                error_message=err_msg,
                summary={
                    "device_serial": device_serial,
                    "execution_mode": "desktop_usb_local",
                    "unhandled_exception": type(exc).__name__,
                },
                idempotency_key=(
                    f"client-special-finish:{run_id}:failed" if is_special else f"client-finish:{run_id}:failed"
                ),
            )
            try:
                sink.on_finish(run_id, fail_summary)
            except Exception:
                logger.warning("Failed to record finish fallback for job %s (run %s)", job_id, run_id, exc_info=True)
            return {"claimed": True, "job_id": job_id, "run_id": run_id, "status": "failed", "error": err_msg}
        finally:
            _stop_progress()
            with self._lock:
                self.active_job_id = None
                self.active_device_serial = None
                self._active_cancel_event = None

    def execute_scheduled_special_task_sync(self, task: dict[str, Any], *, minute_key: str) -> dict[str, Any]:
        """Execute a cron-synced client special task locally, surviving offline periods via WAL."""
        proto: DesktopProtocolClient | None = None
        scope = task.get("_scope")
        task_id = int(task["task_id"])
        if self.sync_service.config.server_url and self.sync_service._has_auth_credentials():
            if not scope or scope != self.sync_service.outbox_scope:
                raise RuntimeError("请先以原账号完成设备登记并同步定时任务")
            proto = self._build_protocol_client(scope)

        sink = LocalWalHttpSink(self.sync_service.outbox, proto, sink_mode="special", scope=scope)
        device_id = task.get("device_id")
        device_serial = str(task.get("device_serial") or task.get("config", {}).get("device_serial") or "")
        local_id = self.sync_service.outbox.next_local_run_id()
        cfg = dict(task.get("config") or {})
        package = str(task.get("app_package") or cfg.get("app_package") or "")
        task_type = str(task.get("task_type") or "performance")
        # Avoid the background flush submitting our own claim before the direct request.
        try:
            with self._flush_lock:
                run_id = sink.create_special_run(
                    local_id,
                    task_id,
                    device_id=int(device_id) if device_id is not None else None,
                    device_serial=device_serial or None,
                    idempotency_key=f"cron-special:{task_id}:{minute_key}",
                )
        except ScheduledRunAlreadyClaimed:
            return {"scheduled": False, "task_id": task_id}
        try:
            summary = self._run_special_executor_sync(
                job_type=task_type,
                task_type=task_type,
                serial=device_serial,
                run_id=run_id,
                package=package,
                cfg=cfg,
                sink=sink,
                job_id=None,
                cancel_event=self._shutdown,
            )
        except Exception as exc:
            logger.exception("Scheduled special task %s failed", task_id)
            summary = RunSummary(
                status="failed",
                duration_ms=0,
                error_message=f"桌面定时执行异常: {str(exc)[:500]}",
                idempotency_key=f"client-special-finish:{run_id}:failed",
            )
            sink.on_finish(run_id, summary)
        return {"scheduled": True, "task_id": task_id, "run_id": run_id, "status": summary.status}

    async def poll_and_execute_once(self) -> dict[str, Any]:
        """Flush outbox, claim at most one queued job, and execute it locally."""
        if not self.sync_service.config.server_url or not self.sync_service._has_auth_credentials():
            return {"claimed": False, "reason": "unauthenticated"}

        await run_worker_thread(self.flush_outbox_due)
        scope = self.sync_service.outbox_scope
        if not scope:
            return {"claimed": False, "reason": "unregistered"}
        proto = self._build_protocol_client(scope)
        job = await run_worker_thread(
            proto.claim_job,
            ["case_run", "ios_case_run", "web_case_run", "mobile_special", "startup", "fluency", "stability"],
        )
        if not job:
            return {"claimed": False}
        job["_scope"] = scope
        return await run_worker_thread(self._execute_claimed_job_sync, job)

    async def wait_events_once(self) -> dict[str, Any]:
        async with self.sync_service.acquire_remote_client() as client:
            resp = await client.get(
                "/api/v1/client-dispatch/events",
                params={"client_id": self.sync_service.config.client_id, "timeout": self.long_poll_timeout_sec},
                headers=self.sync_service._remote_auth_headers(),
                timeout=self.long_poll_timeout_sec + 5.0,
            )
            if resp.status_code in {401, 403, 404}:
                return {"woken": False, "queued_job_count": 0, "cancel_job_ids": [], "status_code": resp.status_code}
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, dict) else {"woken": False, "queued_job_count": 0, "cancel_job_ids": []}

    async def run_loop(self, stop_event: asyncio.Event) -> None:
        """Continuous long-poll dispatch loop with automatic fallback backoff."""
        while not stop_event.is_set():
            if not self.sync_service.config.server_url or not self.sync_service._has_auth_credentials():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=2.0)
                except TimeoutError:
                    pass
                continue

            try:
                events = await self.wait_events_once()
                cancel_ids = [int(jid) for jid in (events.get("cancel_job_ids") or [])]
                if cancel_ids:
                    self.trigger_cancel(cancel_ids)
                if int(events.get("queued_job_count") or 0) > 0:
                    while not stop_event.is_set():
                        result = await self.poll_and_execute_once()
                        if not result.get("claimed"):
                            break
                else:
                    await run_worker_thread(self.flush_outbox_due)
                await asyncio.sleep(0.05 if events.get("woken") else 0.5)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("Desktop dispatch long-poll iteration failed: %s", exc)
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=3.0)
                except TimeoutError:
                    pass
