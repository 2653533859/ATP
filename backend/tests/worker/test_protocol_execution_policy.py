"""协议预检要发生在第一条写操作之前，且执行证据与实际请求一致。"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import websockets

from app.models.bootstrap import load_all_models
from app.models.case import CaseType, RunStatus
from app.worker.case_dispatch import dispatch_case
from app.worker.executors import (
    api_executor,
    graphql_executor,
    grpc_executor,
    multiprotocol_executor,
    websocket_executor,
)

load_all_models()
pytestmark = pytest.mark.asyncio
OK = {"target": "status_code", "expected": 200}


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "*")
    calls, events = [], []

    async def emit(_, payload):
        events.append(payload)

    async def noop(*args):
        pass

    for executor in (api_executor, graphql_executor, grpc_executor, multiprotocol_executor, websocket_executor):
        monkeypatch.setattr(executor, "_safe_publish_run_event", emit)
    monkeypatch.setattr(api_executor, "apply_healing_hook", lambda *_: False)
    monkeypatch.setattr(api_executor, "maybe_enqueue_run_healing", noop)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            calls.append((self.command, self.path))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(
                {
                    "/errors": b'{"data":{"id":1},"errors":[{"message":"operation failed"}]}',
                    "/html": b"<html>oops</html>",
                }.get(self.path, b'{"data":{"id":1}}')
            )

        do_POST = do_GET

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}", calls=calls, events=events)
        finally:
            server.shutdown()
            thread.join(timeout=2)


async def execute(service, config, kind=CaseType.api):
    service.calls.clear()
    service.events.clear()
    steps = []

    async def commit():
        pass

    db = SimpleNamespace(add=steps.append, commit=commit)
    run = SimpleNamespace(id=9, status=RunStatus.running, result_summary={}, trace_id=None)
    case = SimpleNamespace(id=7, case_type=kind, config=config, module_id=None)
    await dispatch_case(db, run, case, {"base_url": service.url})
    if service.events:
        assert service.events[-1]["status"] == run.status.value
        assert [event["step"]["status"] for event in service.events if event["type"] == "step_result"] == [
            item.status.value for item in steps
        ]
    return run, steps


@pytest.mark.parametrize("mixed", [True, False])
async def test_entire_scenario_is_validated_before_any_request(service, mixed):
    write = {"url": service.url + "/write", "method": "POST", "assertions": [OK]}
    for bad in (
        {"assertions": []},
        {"assertions": [None]},
        {"assertions": [OK, {}]},
        {"assertions": [{"target": "body", "operator": "bogus"}]},
        {"assertions": [{"target": "status_code"}]},
        {"assertions": [OK], "depends_on": [1]},
        {"assertions": [OK], "depends_on": [False]},
        {"assertions": [OK], "depends_on": [0.5]},
    ):
        run, steps = await execute(
            service, dict(multi_protocol=mixed, require_assertions=True, steps=[write, {**write, **bad}])
        )
        assert service.calls == [], bad
        assert run.status in (RunStatus.failed, RunStatus.error)
        assert steps[0].status == RunStatus.skipped
        assert steps[1].error_message
    run, _ = await execute(
        service, dict(multi_protocol=mixed, steps=[{**write, "require_assertions": True, "assertions": []}])
    )
    assert run.status == RunStatus.failed and not service.calls


@pytest.mark.parametrize("mixed", [True, False])
async def test_failed_chain_cannot_write_but_independent_branch_runs(service, mixed):
    post = {"url": "/write", "method": "POST", "assertions": [OK]}
    steps = [
        {"url": "/check", "assertions": [{**OK, "expected": 403}]},
        {**post, "depends_on": [0]},
        {**post, "depends_on": [1]},
        {"url": "/independent", "assertions": [OK]},
    ]
    run, records = await execute(service, dict(steps=steps, multi_protocol=mixed, failure_strategy="skip_dependents"))
    assert service.calls == [("GET", "/check"), ("GET", "/independent")]
    assert run.status == RunStatus.failed
    assert [s.status.value for s in records] == ["failed", "skipped", "skipped", "passed"]


@pytest.mark.parametrize("config", [{"steps": []}, {"multi_protocol": True, "steps": []}, {"steps": None}])
async def test_explicitly_empty_api_cannot_pass(service, config):
    run, _ = await execute(service, {**config, "url": service.url + "/write", "method": "POST"})
    assert run.status != RunStatus.passed and run.error_message and not service.calls


async def test_legacy_no_steps_key_still_sends_single_request(service):
    run, _ = await execute(service, {"url": "/old", "assertions": [OK]})
    assert run.status == RunStatus.passed and service.calls == [("GET", "/old")]


@pytest.mark.parametrize("kind", [CaseType.api, CaseType.graphql])
@pytest.mark.parametrize(
    "endpoint,assertion,expected",
    [
        ("/errors", OK, "failed"),
        ("/html", OK, "failed"),
        ("/errors", {"target": "body", "expression": "$.data.id", "expected": 1}, "failed"),
        ("/errors", {"target": "graphql_errors", "operator": "exists"}, "passed"),
        ("/ok", {"target": "graphql_errors", "operator": "exists"}, "failed"),
    ],
)
async def test_graphql_defaults_and_explicit_error_expectations(service, kind, endpoint, assertion, expected):
    step = {"protocol": "graphql", "endpoint": service.url + endpoint, "query": "{ id }", "assertions": [assertion]}
    run, steps = await execute(service, {"steps": [step]}, kind)
    assert run.status.value == steps[0].status.value == expected
    assert steps[0].response_data["assertions"][-1]["passed"] == (expected == "passed")


@pytest.mark.parametrize("kind", [CaseType.api, CaseType.websocket])
async def test_websocket_asserts_each_frame_and_stops_on_first_failure(service, monkeypatch, kind):
    reads = []

    class Connection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def recv(self):
            reads.append(1)
            return json.dumps({"id": len(reads)})

    monkeypatch.setattr(websockets, "connect", lambda *args, **kw: Connection())
    receive = {
        "action": "receive",
        "assertions": [{"target": "body", "expression": "$.id", "expected": 2}],
        "extractions": [{"variable": "first", "expression": "$.id"}],
    }
    step = {"protocol": "websocket", "url": "ws://localhost/test", "messages": [receive, receive]}
    run, steps = await execute(service, {"steps": [step], "require_assertions": True}, kind)
    assert run.status == steps[0].status == RunStatus.failed
    assert len(reads) == 1
    assert steps[0].response_data["assertions"][0]["passed"] is False
    assert steps[0].response_data["extractions"][0]["value"] == 1
    if kind == CaseType.api:
        run, _ = await execute(service, {"steps": [{**step, "messages": [receive]}, {"url": "/item/{{first}}"}]})
        assert run.status == RunStatus.passed and service.calls == [("GET", "/item/2")]


@pytest.mark.parametrize("kind", [CaseType.api, CaseType.grpc])
@pytest.mark.parametrize("status", ["UNAVAILABLE", "DEADLINE_EXCEEDED"])
async def test_rpc_error_requires_explicit_matching_status_and_other_assertions(service, kind, status):
    from concurrent.futures import ThreadPoolExecutor

    import grpc

    def abort(request, context):
        context.abort(getattr(grpc.StatusCode, status), "unavailable")

    with ThreadPoolExecutor(max_workers=1) as pool:
        server = grpc.server(pool)
        server.add_generic_rpc_handlers(
            (grpc.method_handlers_generic_handler("probe.Check", {"Ping": grpc.unary_unary_rpc_method_handler(abort)}),)
        )
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        try:
            step = dict(
                target=f"127.0.0.1:{port}",
                service="probe.Check",
                method="Ping",
                timeout=2,
                protocol="grpc",
                proto_content='syntax = "proto3"; package probe; message Empty {} service Check { rpc Ping (Empty) returns (Empty); }',
                request_json="{}",
            )
            match = {"target": "grpc_status", "operator": "eq", "expected": status}
            timing = {"target": "duration", "operator": "lt", "expected": 30000}
            for assertions, passed in [
                ([], False),
                ([timing], False),
                ([{**match, "operator": "ne", "expected": "OK"}], False),
                ([{**match, "expected": "NOT_FOUND"}], False),
                ([match, {**timing, "expected": -1}], False),
                ([match, timing], True),
            ]:
                run, records = await execute(service, {"steps": [{**step, "assertions": assertions}]}, kind)
                assert records[0].response_data["grpc_status"] == status
                assert (run.status == RunStatus.passed) == (records[0].status == RunStatus.passed) == passed
        finally:
            server.stop(0).wait(5)


@pytest.mark.parametrize(
    "kind,mixed",
    [
        (CaseType.api, False),
        (CaseType.api, True),
        (CaseType.grpc, False),
        (CaseType.graphql, False),
        (CaseType.websocket, False),
    ],
)
async def test_disabled_steps_never_issue_requests_or_report_success(service, kind, mixed):
    cfg = {
        "multi_protocol": mixed,
        "steps": [
            {"method": "POST", "url": service.url + "/write", "disabled": True, "require_assertions": True},
            {"method": "POST", "url": service.url + "/dependent", "depends_on": [0]},
        ],
    }
    run, steps = await execute(service, cfg, kind)
    assert not service.calls and run.status == RunStatus.skipped
    assert [s.status for s in steps] == [RunStatus.skipped, RunStatus.skipped]
    assert run.result_summary["warning"] == "all_steps_skipped"


@pytest.mark.parametrize("mixed", [False, True])
async def test_disabled_write_does_not_block_unrelated_checks(service, mixed):
    run, steps = await execute(
        service,
        {
            "multi_protocol": mixed,
            "failure_strategy": "stop",
            "steps": [
                {"method": "POST", "url": service.url + "/write", "disabled": True, "assertions": [OK]},
                {"url": service.url + "/independent", "assertions": [OK], "depends_on": []},
            ],
        },
    )
    assert run.status == RunStatus.passed
    assert [s.status for s in steps] == [RunStatus.skipped, RunStatus.passed]
    assert service.calls == [("GET", "/independent")]


@pytest.mark.parametrize("mixed", [False, True])
@pytest.mark.parametrize(
    "invalid",
    [
        {"protocol": "smtp", "assertions": [OK]},
        {"protocol": {"name": "http"}, "assertions": [OK]},
        {"assertions": [{"target": "status_code", "expected": "  "}]},
        {"assertions": [{"target": "schema", "schema": {"type": "missing"}}]},
        {"assertions": [{"target": "json_schema", "schema": "not-json"}]},
        {"assertions": [{"target": "schema", "schema_asset_id": 1.5}]},
        {"assertions": [{"target": "json_schema", "schema_asset_id": 7}]},
    ],
)
async def test_invalid_later_protocol_or_schema_prevents_earlier_post(service, mixed, invalid):
    write = {"url": "/write", "method": "POST", "assertions": [OK]}
    run, steps = await execute(
        service, dict(steps=[write, {**write, **invalid}], require_assertions=True, multi_protocol=mixed)
    )
    assert service.calls == []
    assert run.status == RunStatus.failed
    assert [r.status.value for r in steps] == ["skipped", "failed"]
    assert steps[1].error_message


@pytest.mark.parametrize("mixed", [False, True])
async def test_disabled_malformed_assertions_and_valid_schema(service, mixed):
    steps = [
        {"method": "POST", "url": "/disabled", "disabled": True, "assertions": [None]},
        {"url": "/read", "assertions": [{"target": "json_schema", "schema": {"required": ["data"]}}]},
    ]
    run, records = await execute(service, dict(steps=steps, require_assertions=True, multi_protocol=mixed))
    assert service.calls == [("GET", "/read")]
    assert run.status == RunStatus.passed
    assert [r.status.value for r in records] == ["skipped", "passed"]
