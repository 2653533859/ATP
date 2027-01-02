"""导出包 - 报告缓存、封面 Logo SSRF 防护与 PDF 渲染。

可被测试 monkeypatch 的符号通过 ``app.api.v1.exports`` 模块访问。
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
from urllib.parse import urlparse, urlunparse
from weakref import WeakKeyDictionary

from fastapi import HTTPException

import app.api.v1.exports as _exp
from app.models.case import TestRun

_PDF_RENDER_SEMAPHORES: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()
_MAX_COVER_LOGO_BYTES = 512 * 1024
_ALLOWED_LOGO_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


def _get_pdf_render_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _PDF_RENDER_SEMAPHORES.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(2)
        _PDF_RENDER_SEMAPHORES[loop] = sem
    return sem


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


async def _resolve_cover_logo_target(value: str | None) -> tuple[str, str | None] | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        if _exp.validate_public_http_url is _exp._DEFAULT_VALIDATE_PUBLIC_HTTP_URL:
            safe_url, pinned_ip = await asyncio.to_thread(_exp.resolve_public_http_url, value.strip())
            return safe_url, pinned_ip
        safe_url = await asyncio.to_thread(_exp.validate_public_http_url, value.strip())
        if not safe_url:
            return None
        return safe_url, None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"封面 Logo 地址不安全: {exc}") from exc


async def _validate_cover_logo_url(value: str | None) -> str | None:
    resolved = await _resolve_cover_logo_target(value)
    return resolved[0] if resolved else None


async def _inline_cover_logo_for_pdf(value: str | None) -> str | None:
    """拉取公网封面 Logo 并内联为 data URI，禁止 HTTP 重定向与 DNS Rebinding 绕过 SSRF 校验。"""
    resolved = await _resolve_cover_logo_target(value)
    if not resolved:
        return None
    safe_url, pinned_ip = resolved
    parsed = urlparse(safe_url)
    hostname = parsed.hostname or ""
    request_url = safe_url
    headers: dict[str, str] = {}
    extensions: dict[str, str] = {}
    if pinned_ip and hostname:
        ip_host = f"[{pinned_ip}]" if ":" in pinned_ip else pinned_ip
        host_header = f"[{hostname}]" if ":" in hostname else hostname
        port_part = f":{parsed.port}" if parsed.port is not None else ""
        request_url = urlunparse(parsed._replace(netloc=f"{ip_host}{port_part}"))
        headers["Host"] = f"{host_header}{port_part}"
        if parsed.scheme == "https" and not _is_ip_literal(hostname):
            extensions["sni_hostname"] = hostname
    try:
        async with _exp.httpx.AsyncClient(follow_redirects=False, timeout=5.0) as client:
            async with client.stream(
                "GET",
                request_url,
                headers=headers or None,
                extensions=extensions or None,
            ) as resp:
                if 300 <= resp.status_code < 400:
                    raise HTTPException(status_code=400, detail="封面 Logo 地址不允许重定向")
                if resp.status_code != 200:
                    raise HTTPException(status_code=400, detail=f"封面 Logo 拉取失败 (HTTP {resp.status_code})")
                content_type = (resp.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
                if content_type not in _ALLOWED_LOGO_CONTENT_TYPES:
                    raise HTTPException(status_code=400, detail="不支持的封面 Logo 图片类型")
                content_length = resp.headers.get("content-length")
                if content_length:
                    try:
                        if int(content_length) > _MAX_COVER_LOGO_BYTES:
                            raise HTTPException(status_code=400, detail="封面 Logo 大小不能超过 512KB")
                    except ValueError:
                        pass
                buf = bytearray()
                async for chunk in resp.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > _MAX_COVER_LOGO_BYTES:
                        raise HTTPException(status_code=400, detail="封面 Logo 大小不能超过 512KB")
                raw_bytes = bytes(buf)
    except _exp.httpx.HTTPError as exc:
        raise HTTPException(status_code=400, detail=f"封面 Logo 拉取失败: {exc}") from exc
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


def _report_cache_object_name(run: TestRun, template_mode: str, cover_signature: str) -> str:
    """按运行更新时间、模板、封面和迭代版本生成 MinIO 缓存键。"""
    ts = ""
    if run.updated_at:
        ts = run.updated_at.strftime("%Y%m%d%H%M%S%f")
    suffix = hashlib.md5(
        f"s01-v3|{template_mode}|{cover_signature}|{ts}".encode(),
        usedforsecurity=False,
    ).hexdigest()[:12]
    return f"reports/run-{run.id}/{template_mode}-{suffix}.html"


def _try_read_cached_report(object_name: str) -> bytes | None:
    try:
        return _exp.read_bytes(object_name)
    except Exception:
        return None


def _try_write_cached_report(object_name: str, html: str) -> None:
    try:
        from app.core.minio_client import upload_bytes

        upload_bytes(object_name, html.encode("utf-8"), content_type="text/html; charset=utf-8")
    except Exception as exc:
        _exp.logger.warning(f"report cache write skipped: {exc}")


async def _render_pdf_from_html(html: str) -> bytes:
    from playwright.async_api import async_playwright

    sem = _get_pdf_render_semaphore()
    try:
        await asyncio.wait_for(sem.acquire(), timeout=30.0)
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=503, detail="PDF 渲染服务繁忙，请稍后重试") from exc

    async def _render_once() -> bytes:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page()

                async def _block_network(route) -> None:
                    url = str(getattr(getattr(route, "request", None), "url", "") or "").lower()
                    if url.startswith("about:") or url.startswith("data:image/"):
                        await route.continue_()
                        return
                    await route.abort()

                await page.route("**/*", _block_network)
                await page.set_content(html, wait_until="load")
                return await page.pdf(
                    format="A4",
                    print_background=True,
                    margin={
                        "top": "20mm",
                        "bottom": "20mm",
                        "left": "15mm",
                        "right": "15mm",
                    },
                )
            finally:
                try:
                    await asyncio.wait_for(browser.close(), timeout=5.0)
                except Exception:
                    pass

    try:
        try:
            return await asyncio.wait_for(_render_once(), timeout=60.0)
        except asyncio.TimeoutError as exc:
            raise HTTPException(status_code=504, detail="PDF 渲染超时，请稍后重试") from exc
    finally:
        sem.release()
