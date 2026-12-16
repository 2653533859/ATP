"""CLI entrypoint used by Electron to spawn the ATP-Desktop local gateway."""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import sys
from pathlib import Path

import uvicorn

from desktop.gateway.app import create_gateway_app
from desktop.gateway.config import load_or_create_config, save_config


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run ATP-Desktop local Python engine gateway.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--server-url", default=None)
    parser.add_argument("--adb-path", default=None)
    parser.add_argument("--scrcpy-jar", default=None)
    parser.add_argument("--frontend-dist", default=None)
    parser.add_argument("--data-dir", default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    config = load_or_create_config(
        persist=False,
        data_dir=Path(args.data_dir) if args.data_dir else None,
        server_url=args.server_url,
        adb_path=args.adb_path,
        scrcpy_server_path=args.scrcpy_jar,
        frontend_dist_dir=Path(args.frontend_dist) if args.frontend_dist else None,
    )
    config.listen_host = args.host
    config.listen_port = int(args.port)

    host_family = socket.AF_INET6 if ":" in args.host else socket.AF_INET
    sock = socket.socket(host_family, socket.SOCK_STREAM)
    if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((args.host, int(args.port)))
    sock.listen(128)
    sock.setblocking(False)
    bound_port = sock.getsockname()[1]
    config.listen_port = bound_port

    def on_ready() -> None:
        # Only the gateway that owns this outbox may persist its configuration.
        save_config(config)
        host_url = f"[{args.host}]" if ":" in args.host and not args.host.startswith("[") else args.host
        ready_payload = {
            "status": "ready",
            "host": args.host,
            "port": bound_port,
            "url": f"http://{host_url}:{bound_port}",
            "client_id": config.client_id,
        }
        print(json.dumps(ready_payload, ensure_ascii=False), flush=True)

    try:
        app = create_gateway_app(config, on_ready=on_ready)
        server = uvicorn.Server(
            uvicorn.Config(app=app, host=args.host, port=bound_port, log_level="warning", access_log=False)
        )
        asyncio.run(server.serve(sockets=[sock]))
        if not server.started:
            return 1
    except KeyboardInterrupt:
        pass
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
