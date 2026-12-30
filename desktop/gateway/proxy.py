"""HTTP reverse-proxy helpers with cookie rewriting for local 127.0.0.1 gateway."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Iterable
from contextlib import AsyncExitStack
from typing import TYPE_CHECKING

import httpx
from fastapi import HTTPException, Request, Response

if TYPE_CHECKING:
    from desktop.gateway.sync import DesktopDeviceSyncService

logger = logging.getLogger(__name__)
_RECONNECT_DELAYS = (0.2, 0.6)
_RECONNECT_WINDOW = 3.0

_HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
        "x-local-token",
    }
)
_DOMAIN_ATTR_RE = re.compile(r";\s*Domain=[^;]*", flags=re.IGNORECASE)
_SECURE_ATTR_RE = re.compile(r";\s*Secure(?=\s*;|\s*$)", flags=re.IGNORECASE)
_SAMESITE_NONE_RE = re.compile(r";\s*SameSite=None(?=\s*;|\s*$)", flags=re.IGNORECASE)


def build_upstream_headers(request: Request) -> list[tuple[str, str]]:
    """Copy request headers for upstream control-plane forwarding."""
    forwarded: list[tuple[str, str]] = []
    has_xhr = False
    for key, value in request.headers.raw:
        name = key.decode("latin-1").lower()
        if name in _HOP_BY_HOP_HEADERS:
            continue
        if name == "x-requested-with":
            has_xhr = True
        if name == "x-atp-client-mode" and value.decode("latin-1").strip().lower() == "client":
            forwarded.append((key.decode("latin-1"), "server"))
            continue
        forwarded.append((key.decode("latin-1"), value.decode("latin-1")))
    if not has_xhr and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        forwarded.append(("X-Requested-With", "XMLHttpRequest"))
    forwarded.append(("X-ATP-Desktop-Proxy", "1"))
    return forwarded


def rewrite_set_cookie_for_loopback(header_value: str) -> str:
    """Make upstream HTTPS/domain cookies accepted by ``http://127.0.0.1`` Electron views."""
    cleaned = _DOMAIN_ATTR_RE.sub("", header_value)
    cleaned = _SECURE_ATTR_RE.sub("", cleaned)
    cleaned = _SAMESITE_NONE_RE.sub("; SameSite=Lax", cleaned)
    return cleaned


def apply_upstream_response_headers(
    target: Response,
    raw_headers: Iterable[tuple[bytes, bytes]],
) -> None:
    """Copy upstream response headers safely, rewriting ``Set-Cookie`` for loopback."""
    has_content_type = False
    for raw_key, raw_value in raw_headers:
        name = raw_key.decode("latin-1")
        lower = name.lower()
        if lower in _HOP_BY_HOP_HEADERS or lower == "content-encoding":
            continue
        value = raw_value.decode("latin-1")
        if lower == "content-type":
            # 只保留一条上游原值，尤其不能给 text/* 隐式补上另一份 charset。
            if not has_content_type:
                target.headers[lower] = value
                has_content_type = True
        elif lower == "set-cookie":
            target.headers.append("set-cookie", rewrite_set_cookie_for_loopback(value))
        else:
            target.headers.append(name, value)


def is_event_stream(response: httpx.Response) -> bool:
    types = response.headers.get_list("content-type")
    return bool(types) and types[0].partition(";")[0].strip().lower() == "text/event-stream"


async def send_upstream(
    service: DesktopDeviceSyncService,
    request: Request,
    upstream_path: str,
    stream_stack: AsyncExitStack,
) -> httpx.Response:
    """只在响应交给下游之前恢复短时断连。事件流的连接由调用者接管。"""
    server = service.config.server_url
    body = await request.body()
    url = f"{upstream_path}?{request.url.query}" if request.url.query else upstream_path
    headers = build_upstream_headers(request)
    stream = "text/event-stream" in request.headers.get("accept", "").lower() or upstream_path.endswith("/stream")
    timeout = httpx.Timeout(connect=15.0, read=300.0, write=60.0, pool=15.0) if stream else 60.0
    safe_read = request.method in {"GET", "HEAD"} and not body and not stream
    deadline = asyncio.get_running_loop().time() + _RECONNECT_WINDOW
    attempt = 0
    while True:
        async with AsyncExitStack() as lease:
            client = await lease.enter_async_context(service.acquire_remote_client())
            if service.config.server_url != server:
                raise HTTPException(status_code=502, detail="upstream_changed: 服务端地址已变更，请重新发起请求")
            response = None
            try:
                outgoing = client.build_request(
                    method=request.method, url=url, headers=headers, content=body or None, timeout=timeout
                )
                response = await client.send(outgoing, stream=True)
                lease.push_async_callback(response.aclose)
                if is_event_stream(response):
                    stream_stack.push_async_callback(lease.pop_all().aclose)
                else:
                    await response.aread()
                return response
            except httpx.HTTPError as exc:
                disconnected = isinstance(exc, (httpx.NetworkError, httpx.RemoteProtocolError))
                if disconnected:
                    await service.close_remote_client(if_current=client)
                retry = (
                    disconnected
                    and safe_read
                    and (response is None or response.is_success)
                    and attempt < len(_RECONNECT_DELAYS)
                    and asyncio.get_running_loop().time() + _RECONNECT_DELAYS[attempt] <= deadline
                    and service.config.server_url == server
                )
                logger.warning(
                    "Upstream %s %s failed: %s, attempt=%d retry=%s",
                    request.method,
                    "send" if response is None else "read",
                    type(exc).__name__,
                    attempt + 1,
                    retry,
                )
                if not retry:
                    raise HTTPException(
                        status_code=502,
                        detail="upstream_unreachable: 无法连接服务端",
                        headers={
                            "X-ATP-Gateway-Error": type(exc).__name__,
                            "X-ATP-Gateway-Attempts": str(attempt + 1),
                        },
                    ) from exc
        # 等待期间不占用连接，避免网络切换时连续取到同一批失效的空闲连接。
        await asyncio.sleep(_RECONNECT_DELAYS[attempt])
        attempt += 1
