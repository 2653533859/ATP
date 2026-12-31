"""Single-node deployment continuity, failure handling and release identity."""

from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "deploy" / "cloud-web"
NGINX = (WEB / "nginx.conf").read_text(encoding="utf-8")


@pytest.fixture
def rollout():
    spec = importlib.util.spec_from_file_location("atp_rollout", WEB / "rollout.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def deployment():
    backend = {
        "name": "backend",
        "image": "registry.local/atp/backend:abc12345",
        "command": ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"],
        "ports": [{"name": "http", "containerPort": 8000}],
        "envFrom": [{"secretRef": {"name": "atp"}}],
        "readinessProbe": {"httpGet": {"port": "http", "path": "/health"}},
        "livenessProbe": {"httpGet": {"port": "http", "path": "/health"}},
    }
    template = {
        "metadata": {"labels": {"app.kubernetes.io/component": "backend"}},
        "spec": {"hostNetwork": True, "containers": [backend]},
    }
    return {"metadata": {"name": "site-atp-backend"}, "spec": {"replicas": 1, "template": template}}


def site(rollout):
    return rollout.Site(
        SimpleNamespace(namespace="site", web="web", host="127.0.0.1", port=8080, backend_port=8000, tag="def12345")
    )


def test_standby_uses_docker_bridge_and_does_not_join_primary_service(rollout):
    source = deployment()
    unchanged = deepcopy(source)
    ip = "172.17.0.1"
    pod = rollout.standby_pod(source, ip, 8000, 31000)
    assert source == unchanged
    assert "app.kubernetes.io/component" not in pod["metadata"]["labels"]
    assert not pod["spec"]["automountServiceAccountToken"]
    backend = pod["spec"]["containers"][0]
    assert backend["command"][-4:] == ["--host", ip, "--port", "31000"]
    assert backend["image"].endswith(":abc12345")
    assert backend["envFrom"] == [{"secretRef": {"name": "atp"}}]
    assert backend["ports"] == [{"name": "http", "containerPort": 31000, "hostPort": 31000, "hostIP": ip}]
    assert not {"readinessProbe", "livenessProbe", "startupProbe"}.intersection(backend)
    assert "readinessProbe" in source["spec"]["template"]["spec"]["containers"][0]


@pytest.mark.parametrize("port", [8000, 31000])
def test_verify_both_endpoints_from_nginx_when_host_cannot_reach_docker_bridge(rollout, monkeypatch, port):
    current = site(rollout)
    requests = []
    base = f"http://host.docker.internal:{port}"

    def docker(*args):
        assert args[:4] == ("wget", "-T", "5", "-qO-")
        requests.append(args[-1])
        if len(requests) == 1:
            raise subprocess.CalledProcessError(1, args)
        if args[-1].endswith("/health"):
            return '{"status":"starting"}' if len(requests) == 2 else '{"status":"ok"}'
        return '{"mode":"client"}' if len(requests) == 4 else '{"mode":"server"}'

    monkeypatch.setattr(rollout, "get", lambda *_: pytest.fail("Host cannot access the Docker gateway"))
    monkeypatch.setattr(rollout.time, "sleep", lambda *_: None)
    monkeypatch.setattr(current, "docker", docker)
    current.check_upstream(port, timeout=1)
    assert requests == [base + "/health"] * 2 + [base + "/health", base + "/api/v1/runtime"] * 2


def test_reject_persistent_unreachable_upstream(rollout, monkeypatch):
    current = site(rollout)

    def unreachable(*args):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(current, "docker", unreachable)
    with pytest.raises(TimeoutError, match="31000"):
        current.check_upstream(31000, timeout=0)


@pytest.mark.parametrize("change", ["replicas", "network", "command", "port"])
def test_reject_unsupported_primary_layout(rollout, change):
    source = deployment()
    spec = source["spec"]["template"]["spec"]
    if change == "replicas":
        source["spec"]["replicas"] = 2
    elif change == "network":
        spec["hostNetwork"] = False
    elif change == "command":
        spec["containers"][0]["command"][0] = "gunicorn"
    with pytest.raises(ValueError):
        rollout.standby_pod(source, "172.17.0.1", 8000, 8000 if change == "port" else 31000)


def test_reload_switches_all_routes_and_keeps_previous_lazy_chunks(rollout):
    original = "  root /usr/share/nginx/html;\n  root /usr/share/nginx/html;\n"
    v1 = "/usr/share/nginx/atp-abc12345-aaaaaaaa"
    v2 = "/usr/share/nginx/atp-def12345-bbbbbbbb"
    first = rollout.render(NGINX, rollout.active_root(original), v1, "abc12345")
    next_config = rollout.render(NGINX, rollout.active_root(first), v2, "def12345")
    assert rollout.active_root(next_config) == v2
    assert "root " + v1 + "; # previous" in next_config
    assert "try_files $uri @previous_assets;" in next_config
    temporary = rollout.route(next_config, 8000, 31000)
    assert temporary.count("proxy_pass http://host.docker.internal:31000;") == 3
    assert "host.docker.internal:8000" not in temporary
    with pytest.raises(ValueError):
        rollout.route(temporary, 8000, 31001)
    with pytest.raises(ValueError):
        rollout.active_root("root /unmanaged/path;")


@pytest.mark.parametrize("draining", [False, True])
def test_reload_waits_for_old_workers_not_just_the_signal(rollout, monkeypatch, draining):
    current = site(rollout)
    observed = []
    processes = iter(
        [
            "1 nginx: worker process is shutting down\n3 nginx: worker process"
            if draining
            else "1 nginx: worker process",
            "1 nginx: worker process is shutting down\n2 nginx: worker process",
            "2 nginx: worker process",
        ]
    )

    def fake_run(*cmd, stdin=None):
        if "top" in cmd:
            observed.append("inspect")
            return next(processes)
        assert "nginx -t && nginx -s reload" in cmd[-1] and stdin == NGINX
        observed.append("reload")

    monkeypatch.setattr(rollout, "run", fake_run)
    monkeypatch.setattr(rollout.time, "sleep", lambda *_: None)
    current.reload(NGINX)
    assert observed == ["inspect", "reload", "inspect", "inspect"]


@pytest.mark.parametrize(
    "failure", [None, "stage", "standby", "reach", "upgrade", "unhealthy", "primary_network", "new_index"]
)
def test_cutover_order_and_recovery(rollout, monkeypatch, tmp_path, failure):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "deploy/cloud-web").mkdir(parents=True)
    (tmp_path / "deploy/cloud-web/nginx.conf").write_text(NGINX, encoding="utf-8")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist/index.html").write_bytes(b"next")
    current = site(rollout)
    events = []

    def event(key):
        events.append(key)
        if key == failure:
            raise RuntimeError(key)

    def run(*args, stdin=None, **kwargs):
        if "ps" in args:
            return "web\n"
        if "nodes" in args:
            return "node/single-node\n"
        if "network" in args:
            return '[{"IPAM":{"Config":[{"Gateway":"127.0.0.1"}]}}]'
        if "create" in args:
            assert json.loads(stdin)["kind"] == "Pod"
            event("create")
        elif "delete" in args:
            event("delete")
        elif "wait" in args:
            event("standby")
        else:
            pytest.fail(str(args))

    def docker(*args):
        if args[0] == "cat":
            return NGINX
        if args[0] == "grep":
            return "127.0.0.1 host.docker.internal"
        if args[0] == "wget":
            if args[-1].endswith("/health"):
                if ":8000/" in args[-1] and failure == "unhealthy":
                    raise RuntimeError("unhealthy")
                return '{"status":"ok"}'
            event("primary_network" if ":8000/" in args[-1] else "reach")
            return '{"mode":"server"}'
        assert args[:3] == ("rm", "-rf", "--") and args[-1].startswith("/usr/share/nginx/atp-def12345-")
        event("clean")

    def switch(config):
        if config.startswith("# ATP standby"):
            event("via_standby")
        elif config == NGINX:
            event("restore")
        else:
            assert config.startswith("# ATP release def12345")
            event("via_new")

    monkeypatch.setattr(rollout, "run", run)
    monkeypatch.setattr(rollout, "get", lambda *a: b"original")
    monkeypatch.setattr(rollout, "wait_for", lambda check, *a, **kw: check())
    monkeypatch.setattr(current, "docker", docker)
    monkeypatch.setattr(current, "check_config", lambda *_: event("nginx_check"))
    monkeypatch.setattr(current, "stage", lambda *_: event("stage"))
    monkeypatch.setattr(current, "deployment", deployment)
    monkeypatch.setattr(current, "reload", switch)
    monkeypatch.setattr(current, "probe", lambda idx: event("new_index" if idx == b"next" else "old_index"))
    monkeypatch.setattr(current, "helm_upgrade", lambda dry_run=False: event("helm_check" if dry_run else "upgrade"))
    if not failure:
        current.publish()
        assert events == [
            "helm_check",
            "nginx_check",
            "old_index",
            "create",
            "stage",
            "standby",
            "reach",
            "via_standby",
            "old_index",
            "upgrade",
            "primary_network",
            "via_new",
            "new_index",
            "delete",
        ]
        return
    with pytest.raises(RuntimeError, match=failure):
        current.publish()
    if failure in {"stage", "standby", "reach"}:
        assert "upgrade" not in events and "via_standby" not in events
        assert events[-2:] == ["delete", "clean"]
    elif failure in {"unhealthy", "primary_network"}:
        assert "via_new" not in events
        assert events[-2:] == ["via_standby", "old_index"]
        assert "delete" not in events and "clean" not in events
    else:
        assert events.index("via_standby") < events.index("upgrade")
        assert events[-4:] == ["restore", "old_index", "delete", "clean"]


def test_public_entry_is_never_force_removed_by_windows_deployer():
    script = (ROOT / "scripts/deploy-linux.ps1").read_text(encoding="utf-8-sig")
    assert "docker rm -f atp-cloud-web" not in script
    assert "python3 -u deploy/cloud-web/rollout.py" in script
    assert "# ATP release $currentCommit" in script
    assert "registry.local/atp/frontend:$currentCommit" in script
