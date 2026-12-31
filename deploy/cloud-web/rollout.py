"""Single-node ATP rollout. Keep the existing Docker listener through the hostNetwork upgrade."""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
from http.client import HTTPConnection, HTTPException
from ipaddress import IPv4Address
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from uuid import uuid4

CONF = "/etc/nginx/conf.d/default.conf"
ROOT = "/usr/share/nginx/html"
RELEASE_ROOT = r"/usr/share/nginx/atp-[a-f0-9]{7,40}-[a-f0-9]{8}"
HOST = "host.docker.internal"
RUNTIME = "/api/v1/runtime"


def run(*args: str, stdin: str | None = None, timeout: int = 60) -> str:
    return subprocess.run(
        args, input=stdin or "", stdout=subprocess.PIPE, check=True, text=True, timeout=timeout
    ).stdout


def get(host: str, port: int, path: str) -> bytes:
    conn = HTTPConnection(host, port, timeout=5)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"{host}:{port}{path} returned {response.status}")
        return response.read()
    finally:
        conn.close()


def wait_for(check, description: str, timeout: int = 90) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            if check():
                return
        except (OSError, HTTPException, RuntimeError, ValueError) as error:
            if time.monotonic() >= deadline:
                raise TimeoutError(description) from error
        if time.monotonic() >= deadline:
            raise TimeoutError(description)
        time.sleep(0.5)


def standby_pod(deployment: dict, ip: str, primary: int, port: int) -> dict:
    """Reuse the running version and env references, never the Deployment/Service selector."""
    spec = deployment["spec"]
    pod = deepcopy(spec["template"]["spec"])
    if spec["replicas"] != 1 or not pod.get("hostNetwork") or len(pod["containers"]) != 1:
        raise ValueError("Expected one single-node hostNetwork backend")
    container = pod["containers"][0]
    command = container["command"]
    if (
        container["name"] != "backend"
        or command[:2] != ["uvicorn", "app.main:app"]
        or command[command.index("--port") + 1] != str(primary)
        or len(container["ports"]) != 1
        or container["ports"][0].get("containerPort") != primary
        or primary == port
    ):
        raise ValueError("Unknown backend command or port")
    command[command.index("--host") + 1] = ip
    command[command.index("--port") + 1] = str(port)
    container["ports"] = [{"name": "http", "containerPort": port, "hostPort": port, "hostIP": ip}]
    # The host (including kubelet) cannot reliably connect to its own bridge on WSL.
    # This temporary Pod has no Service. Only the Nginx-side checks below enable traffic.
    for name in ("readinessProbe", "livenessProbe", "startupProbe"):
        container.pop(name, None)
    pod["automountServiceAccountToken"] = False
    name = deployment["metadata"]["name"] + "-standby"
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "labels": {"atp-rollout": name}}, "spec": pod}


def active_root(config: str) -> str:
    # Both the original two location roots and the new server-level root are supported.
    roots = re.findall(r"^\s*root\s+(\S+);[ \t]*$", config, re.MULTILINE)
    if len(set(roots)) != 1 or not re.fullmatch(f"{ROOT}|{RELEASE_ROOT}", roots[0]):
        raise ValueError("Unknown Nginx static root")
    return roots[0]


def route(config: str, primary: int, standby: int) -> str:
    upstream = f"proxy_pass http://{HOST}:{primary};"
    if config.count(upstream) != 3 or config.count("proxy_pass ") != 3:
        raise ValueError("Expected the ATP API, mock and WebSocket upstreams")
    return config.replace(upstream, f"proxy_pass http://{HOST}:{standby};")


def render(config: str, previous: str, root: str, tag: str) -> str:
    current = f"    root {ROOT};\n"
    fallback = f"root {ROOT}; # previous"
    if config.count(current) != 1 or config.count(fallback) != 1:
        raise ValueError("Expected versioned root and previous asset fallback")
    return f"# ATP release {tag}\n" + config.replace(current, f"    root {root};\n").replace(
        fallback, f"root {previous}; # previous"
    )


class Site:
    def __init__(self, args: argparse.Namespace):
        self.ns = args.namespace
        self.deploy = f"{self.ns}-atp-backend"
        self.web = args.web
        self.host = str(args.host)
        self.port = args.port
        self.primary = args.backend_port
        self.tag = args.tag
        self.kube = ("kubectl", "-n", self.ns)

    def docker(self, *args: str, stdin: str | None = None) -> str:
        return run("docker", "exec", "-i", self.web, *args, stdin=stdin)

    def worker_pids(self) -> set[str]:
        processes = run("docker", "top", self.web, "-eo", "pid,args")
        # A rollback can start while workers from an earlier reload are still draining.
        return {line.split()[0] for line in processes.splitlines() if "nginx: worker process" in line}

    def reload(self, config: str) -> None:
        old = self.worker_pids()
        if not old:
            raise RuntimeError("No live Nginx workers")
        self.docker(
            "sh", "-ec", f"cat > {CONF}.new && mv {CONF}.new {CONF} && nginx -t && nginx -s reload", stdin=config
        )

        # HUP only schedules a reload. Old workers may still be serving long polls or sockets.
        def drained() -> bool:
            current = self.worker_pids()
            return bool(current) and old.isdisjoint(current)

        wait_for(drained, "Nginx did not drain old connections; upstream retained")

    def probe(self, index: bytes) -> None:
        if (
            get(self.host, self.port, "/") != index
            or json.loads(get(self.host, self.port, RUNTIME)).get("mode") != "server"
        ):
            raise RuntimeError("Public index or proxied runtime did not match the expected release")

    def check_upstream(self, port: int, *, timeout: int = 90) -> None:
        def fetch(path: str) -> dict:
            try:
                body = self.docker("wget", "-T", "5", "-qO-", f"http://{HOST}:{port}{path}")
            except subprocess.CalledProcessError as exc:
                raise RuntimeError(f"Nginx cannot reach port {port}") from exc
            return json.loads(body)

        def ready() -> bool:
            return fetch("/health").get("status") == "ok" and fetch(RUNTIME).get("mode") == "server"

        wait_for(ready, f"Backend not ready on port {port} from Nginx", timeout=timeout)

    def stage(self, root: str) -> None:
        # A unique, immutable directory lets active workers finish on their old files.
        dist = Path("dist")
        if not (dist / "index.html").is_file() or not (dist / "assets").is_dir():
            raise ValueError("Missing built frontend")
        checksums = []
        for p in dist.rglob("*"):
            if p.is_symlink():
                raise ValueError(f"Unexpected link: {p}")
            if p.is_file():
                checksums.append(
                    f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {root}/{p.relative_to(dist).as_posix()}\n"
                )
        self.docker("mkdir", root)
        run("docker", "cp", "dist/.", f"{self.web}:{root}/")
        self.docker("chmod", "-R", "a+rX", root)
        run("docker", "exec", "-i", "--user", "nginx", self.web, "sha256sum", "-c", "-", stdin="".join(checksums))
        print(f"Checked {len(checksums)} files as nginx", flush=True)

    def helm_upgrade(self, *, dry_run: bool = False) -> None:
        version = run("helm", "version", "--short")
        rollback = "--rollback-on-failure" if version.startswith("v4.") else "--atomic"
        options = ["--dry-run=server", "--hide-secret"] if dry_run else [rollback, "--wait"]
        output = run(
            "helm",
            "upgrade",
            self.ns,
            "deploy/helm/atp",
            "-n",
            self.ns,
            "--reuse-values",
            "-f",
            "site-image-overrides.yaml",
            *options,
            "--timeout",
            "7m",
            timeout=960,
        )
        if dry_run:
            return
        Path("helm-upgrade.log").write_text(output, encoding="utf-8")
        run(
            *self.kube,
            "rollout",
            "status",
            "deployment",
            "-l",
            f"app.kubernetes.io/instance={self.ns}",
            "--timeout=120s",
            timeout=150,
        )
        deployment = self.deployment()
        image = deployment["spec"]["template"]["spec"]["containers"][0]["image"]
        if not image.endswith(f"/backend:{self.tag}") or deployment["status"].get("availableReplicas") != 1:
            raise RuntimeError("Unexpected backend release")

    def deployment(self) -> dict:
        return json.loads(run(*self.kube, "get", "deployment", self.deploy, "-o", "json"))

    def check_config(self, config: str) -> None:
        # Parse the candidate without overwriting the configuration used on restart.
        self.docker(
            "sh",
            "-ec",
            'tmp=$(mktemp); trap \'rm -f "$tmp"\' EXIT; cat > "$tmp"; nginx -t -c "$tmp"',
            stdin="events {}\nhttp {\n" + config + "\n}\n",
        )

    def publish(self) -> None:
        self.helm_upgrade(dry_run=True)
        if self.web not in run("docker", "ps", "-a", "--format", "{{.Names}}").splitlines():
            # First publication only. Never recreate an existing listener.
            self.helm_upgrade()
            run("docker", "compose", "-f", "cloud-web/compose.yaml", "up", "-d", "--wait", "atp-web", timeout=180)
            self.probe(Path("dist/index.html").read_bytes())
            return
        original = self.docker("cat", CONF)
        previous = active_root(original)
        root = f"/usr/share/nginx/atp-{self.tag}-{uuid4().hex[:8]}"
        config = Path("deploy/cloud-web/nginx.conf").read_text(encoding="utf-8")
        config = render(route(config, 8000, self.primary), previous, root, self.tag)
        self.check_config(config)
        old_index = get(self.host, self.port, "/")
        self.probe(old_index)
        if len(run("kubectl", "get", "nodes", "-o", "name").splitlines()) != 1:
            raise RuntimeError("This release path requires a single node")
        # Only bind the temporary API to Docker's host gateway, never to the LAN.
        ip = str(IPv4Address(self.docker("grep", "-w", HOST, "/etc/hosts").split()[0]))
        bridge = json.loads(run("docker", "network", "inspect", "bridge"))[0]["IPAM"]["Config"]
        if not any(item.get("Gateway") == ip for item in bridge) or IPv4Address(ip).is_unspecified:
            raise ValueError("Expected a private Docker gateway address")
        with socket.socket() as sock:
            sock.bind((ip, 0))
            port = sock.getsockname()[1]
        pod = standby_pod(self.deployment(), ip, self.primary, port)
        name = "pod/" + pod["metadata"]["name"]
        standby = "# ATP standby\n" + route(original, self.primary, port)
        # A fixed Pod name prevents competing releases from sharing a standby.
        run(*self.kube, "create", "-f", "-", stdin=json.dumps(pod))
        disposable = True
        published = False
        try:
            self.stage(root)
            run(*self.kube, "wait", "--for=condition=Ready", name, "--timeout=120s", timeout=135)
            self.check_upstream(port)
            print(f"Standby ready on Docker gateway port {port}", flush=True)
            disposable = False
            try:
                self.reload(standby)
                self.probe(old_index)
                print("Serving through standby, upgrading primary", flush=True)
                self.helm_upgrade()
                self.check_upstream(self.primary)
                self.reload(config)
                self.probe(Path("dist/index.html").read_bytes())
                published = True
            except BaseException:
                # Prefer the old frontend on a healthy primary. Never tear down
                # the serving standby if a failed rollout left the main port down.
                try:
                    self.check_upstream(self.primary, timeout=30)
                    self.reload(original)
                    self.probe(old_index)
                    disposable = True
                    print("Restored original Nginx configuration", file=sys.stderr)
                except Exception:
                    try:
                        self.reload(standby)
                        self.probe(old_index)
                    except Exception as recovery_error:
                        print(f"Failed to restore standby Nginx configuration: {recovery_error}", file=sys.stderr)
                raise
            disposable = True
        finally:
            if disposable:
                run(*self.kube, "delete", name, "--timeout=90s", timeout=105)
                # Retain the immediately previous version for lazy-loaded assets.
                stale = re.search(r"root (\S+); # previous", original)
                obsolete = (stale[1] if stale else "") if published else root
                if re.fullmatch(RELEASE_ROOT, obsolete) and obsolete != previous:
                    self.docker("rm", "-rf", "--", obsolete)
            else:
                print(
                    f"Standby {self.ns}/{name} retained. Verify primary and drain Nginx before removal.",
                    file=sys.stderr,
                )
        print(f"Activated {self.tag} without replacing {self.web}", flush=True)


def main() -> None:
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--host", type=IPv4Address, required=True)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--web", default="atp-cloud-web")
    parser.add_argument("--namespace", default="atp-single-node")
    parser.add_argument("--backend-port", type=int, default=8000)
    args = parser.parse_args()
    if not re.fullmatch("[a-f0-9]{7,40}", args.tag) or not re.fullmatch("[a-z0-9][a-z0-9-]+", args.web):
        parser.error("Invalid release tag or container")
    with open(f"/run/lock/{args.web}-rollout.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        Site(args).publish()


if __name__ == "__main__":
    main()
