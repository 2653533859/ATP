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
    calls, events, cookies, payloads = [], [], [], []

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
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            payloads.append((self.headers.get("X-Test-Id"), raw))
            calls.append((self.command, self.path))
            cookies.append(self.headers.get("Cookie"))
            self.send_response(200)
            if self.path == "/cookie":
                self.send_header("Set-Cookie", "fresh=test; Path=/")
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
            yield SimpleNamespace(
                url=f"http://127.0.0.1:{server.server_port}",
                calls=calls,
                events=events,
                cookies=cookies,
                payloads=payloads,
            )
        finally:
            server.shutdown()
            thread.join(timeout=2)


async def execute(service, config, kind=CaseType.api, *, variables=None, project_id=None):
    service.calls.clear()
    service.events.clear()
    steps = []

    async def commit():
        pass

    db = SimpleNamespace(add=steps.append, commit=commit)
    run = SimpleNamespace(id=9, status=RunStatus.running, result_summary={}, trace_id=None)
    case = SimpleNamespace(id=7, case_type=kind, config=config, module_id=None, project_id=project_id)
    await dispatch_case(db, run, case, {"base_url": service.url} if variables is None else variables)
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


@pytest.mark.parametrize("legacy_only", [True, False])
async def test_isolated_session_never_reads_writes_or_forwards_cookies(service, monkeypatch, legacy_only):
    loaded, saved = [], []

    async def load(pid):
        loaded.append(pid)
        return [{"name": "legacy", "value": "test", "domain": "127.0.0.1", "path": "/"}]

    async def save(pid, values):
        saved.append(pid)

    monkeypatch.setattr(api_executor, "load_project_api_session", load)
    monkeypatch.setattr(api_executor, "save_project_api_session", save)
    config = {"reuse_api_session": True, "steps": [{"url": "/cookie"}, {"url": "/check"}]}
    if not legacy_only:
        config["session_lifecycle"] = "isolated"
    run, steps = await execute(service, config, project_id=77)
    assert run.status == RunStatus.passed and len(steps) == 2
    assert loaded == saved == ([77] if legacy_only else [])
    if legacy_only:
        assert "legacy=test" in service.cookies[0] and "fresh=test" in service.cookies[1]
    else:
        assert service.cookies == [None, None]


@pytest.mark.parametrize("mixed", [False, True])
@pytest.mark.parametrize(
    "params,query", [({}, "fixed=1&empty="), ({"fixed": "2", "id": "{{id}}"}, "empty=&fixed=2&id=42")]
)
async def test_mixed_and_http_preserve_base_prefix_and_query(service, mixed, params, query):
    steps = [
        {"url": "/item/{{id}}?fixed=1&empty=", "params": params},
        {"url": service.url + "/absolute?x=2"},
    ]
    if mixed:
        steps.append({"protocol": "graphql", "endpoint": "/graphql", "query": "{id}"})
    run, records = await execute(service, {"steps": steps}, variables={"BASE_URL": service.url + "/api/v1/", "id": 42})
    assert run.status == RunStatus.passed
    expected_path = "/api/v1/item/42?" + query
    assert service.calls == [("GET", expected_path), ("GET", "/absolute?x=2")] + (
        [("POST", "/api/v1/graphql")] if mixed else []
    )
    assert records[0].request_data["url"] == service.url + expected_path


@pytest.mark.parametrize("mixed", [False, True])
@pytest.mark.parametrize(
    "target", ["/no-base", "//elsewhere.test/path", "http://", "http://invalid.test:99999/path", "", "{{missing}}/x"]
)
async def test_known_invalid_target_blocks_the_entire_scenario_before_writes(service, mixed, target):
    cfg = {
        "multi_protocol": mixed,
        "steps": [{"url": service.url + "/must-not-write", "method": "POST"}, {"url": target}],
    }
    run, records = await execute(service, cfg, variables={})
    assert not service.calls
    assert run.status == RunStatus.failed
    assert [row.status for row in records] == [RunStatus.skipped, RunStatus.failed]
    assert "地址" in records[-1].error_message


@pytest.mark.parametrize("mixed", [False, True])
async def test_graphql_endpoint_and_disabled_http_follow_same_resolution(service, mixed):
    graphql = {"endpoint": "/graph?key=1", "query": "{id}"}
    steps = [{"url": "//bad", "disabled": True}, {**graphql, "protocol": "graphql"}] if mixed else [graphql]
    run, _ = await execute(
        service,
        {"steps": steps},
        CaseType.api if mixed else CaseType.graphql,
        variables={"base_url": service.url + "/prefix", "BASE_URL": "https://unused.invalid"},
    )
    assert run.status == RunStatus.passed and service.calls == [("POST", "/prefix/graph?key=1")]


@pytest.mark.parametrize("kind", [CaseType.api, CaseType.websocket])
async def test_websocket_rechecks_worker_ownership_before_each_message(service, monkeypatch, kind):
    from app.services.execution_run_leases import ExecutionLeaseConflict, current_case_lease

    sent = []

    class Guard:
        def check_case_action(self):
            if sent:
                raise ExecutionLeaseConflict("stopped")

    class Connection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def send(self, value):
            sent.append(value)

    monkeypatch.setattr(websockets, "connect", lambda *args, **kw: Connection())
    step = {
        "protocol": "websocket",
        "url": "ws://localhost/test",
        "messages": [{"action": "send", "data": "first"}, {"action": "send", "data": "second"}],
    }
    token = current_case_lease.set(Guard())
    try:
        run, _ = await execute(service, {"steps": [step]}, kind)
    finally:
        current_case_lease.reset(token)
    assert sent == ["first"]
    assert run.status != RunStatus.passed


@pytest.mark.parametrize("mixed", [False, True])
async def test_http_does_not_evaluate_dataset_text_as_another_template(service, mixed):
    variables = {"base_url": service.url, "raw": "{{other}}", "other": "unexpected"}
    config = {"multi_protocol": mixed, "steps": [{"url": "/x/{{raw}}", "params": {"k": "{{raw}}"}}]}
    run, _ = await execute(service, config, variables=variables)
    assert run.status == RunStatus.passed
    assert service.calls == [("GET", "/x/%7B%7Bother%7D%7D?k=%7B%7Bother%7D%7D")]


async def test_http_preflight_respects_a_base_defined_in_pre_actions(service):
    config = {
        "steps": [
            {
                "url": "/check",
                "pre_actions": [{"action": "set_variable", "variable": "base_url", "value": service.url + "/v1"}],
            }
        ]
    }
    run, _ = await execute(service, config, variables={})
    assert run.status == RunStatus.passed
    assert service.calls == [("GET", "/v1/check")]


@pytest.mark.parametrize("mixed", [False, True])
async def test_legacy_request_steps_keep_payload_but_do_not_override_flat_requests(service, mixed):
    request = {
        "method": "POST",
        "url": "/legacy?fixed=1",
        "params": {"q": "{{id}}"},
        "headers": {"X-Test-Id": "row-{{id}}"},
        "json": {"id": 42, "tag": "item-{{id}}"},
        "disabled": True,
        "protocol": "unrelated",
        "assertions": [],
    }
    steps = [{"request": request, "assertions": [OK]}, {"url": "/fresh", "request": request, "assertions": [OK]}]
    run, results = await execute(
        service,
        {"multi_protocol": mixed, "steps": steps, "require_assertions": True},
        variables={"base_url": service.url + "/v1", "id": 42},
    )
    assert run.status == RunStatus.passed
    assert service.calls == [("POST", "/v1/legacy?fixed=1&q=42"), ("GET", "/v1/fresh")]
    assert service.payloads[0][0] == "row-42"
    assert json.loads(service.payloads[0][1]) == results[0].request_data["body"] == {"id": 42, "tag": "item-42"}
    assert service.payloads[1] == (None, b"")
    assert "url" not in steps[0] and "body" not in request
