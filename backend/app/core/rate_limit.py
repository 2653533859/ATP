"""API 限流配置。

- 生产环境使用 Redis 存储，保证多副本共享同一计数；测试/开发默认内存存储。
- 反代部署可通过 ``TRUST_PROXY_HEADERS`` 使用可信的 X-Forwarded-For 首地址。
"""

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.config import settings


def _client_key(request: Request) -> str:
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first = forwarded.split(",", 1)[0].strip()
            if first:
                return first
    return get_remote_address(request)


def _storage_uri() -> str | None:
    if settings.RATE_LIMIT_STORAGE_URI:
        return settings.RATE_LIMIT_STORAGE_URI
    if not settings.ATP_LOCAL_MODE and settings.APP_ENV == "production":
        return settings.redis_url(3)
    return None


limiter = Limiter(
    key_func=_client_key,
    storage_uri=_storage_uri(),
    swallow_errors=True,
    in_memory_fallback_enabled=True,
)
