"""
Redis 客户端封装

- publish_run_event：异步发布（供执行器在 asyncio 上下文中调用）
- get_async_redis：异步 Redis 连接（供 FastAPI WebSocket subscribe）
- get_json_cache / set_json_cache：短 TTL JSON 缓存（供统计接口等高频读接口使用）
- delete_json_cache / delete_json_cache_pattern：删除单个或一组缓存键
"""

import asyncio
import json
import weakref

import redis.asyncio as aioredis
from app.core.config import settings


def _redis_url(db: int = 2) -> str:
    return settings.redis_url(db)


# redis.asyncio 的连接绑定创建它的事件循环，跨循环复用会报 "Event loop is closed"。
# 因此连接池按「事件循环 + db + 读超时」缓存：同一循环内复用 TCP 连接，避免每次缓存
# 读写都重新握手；不同循环（Celery 稳定循环 / 临时线程循环）互不干扰。
_loop_pools: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_loopless_pools: dict[tuple[int, float], aioredis.ConnectionPool] = {}


def _current_pool_cache() -> dict[tuple[int, float], aioredis.ConnectionPool]:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return _loopless_pools
    cache = _loop_pools.get(loop)
    if cache is None:
        cache = {}
        _loop_pools[loop] = cache
    return cache


def _connection_pool(db: int, read_timeout: float) -> aioredis.ConnectionPool:
    cache = _current_pool_cache()
    key = (db, read_timeout)
    pool = cache.get(key)
    if pool is None:
        timeout = settings.REDIS_CONNECT_TIMEOUT_SECONDS
        pool = aioredis.ConnectionPool.from_url(
            _redis_url(db),
            decode_responses=True,
            socket_connect_timeout=timeout,
            socket_timeout=read_timeout,
        )
        cache[key] = pool
    return pool


def get_async_redis(db: int = 2, *, socket_timeout: float | None = None) -> aioredis.Redis:
    """返回绑定当前事件循环共享连接池的客户端。

    调用方仍按原契约调用 ``close_async_redis``；注入外部 pool 时 redis-py 的
    ``aclose()`` 只关闭客户端包装（auto_close_connection_pool=False），
    底层连接池在同一事件循环内复用。
    """
    if settings.ATP_LOCAL_MODE:
        raise RuntimeError("Redis is unavailable in Windows local mode")
    timeout = settings.REDIS_CONNECT_TIMEOUT_SECONDS
    read_timeout = timeout if socket_timeout is None else max(0.1, float(socket_timeout))
    return aioredis.Redis(connection_pool=_connection_pool(db, read_timeout))


async def close_async_redis(redis: aioredis.Redis) -> None:
    """Close Redis 5 async clients while keeping older type stubs quiet."""
    await redis.aclose()  # type: ignore[attr-defined]


async def close_loop_redis_pools() -> None:
    """Disconnect and drop cached Redis connection pools bound to the current loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    cache = _loop_pools.pop(loop, None)
    if not cache:
        return
    for pool in cache.values():
        try:
            await pool.disconnect()
        except Exception:
            pass


async def publish_run_event(run_id: int, payload: dict, run_type: str = "case") -> None:
    """发布执行事件到按类型隔离的 Redis channel。

    ``TestRun`` 与 ``MobileSpecialRun`` 使用独立的数据表，ID 可能相同；
    将类型写入 channel 可以避免两个运行的实时消息互相串流。
    """
    if run_type not in {"case", "mobile"}:
        raise ValueError(f"unsupported run type: {run_type}")
    if settings.ATP_LOCAL_MODE:
        return
    r = get_async_redis()
    try:
        await r.publish(f"atp:run:{run_type}:{run_id}", json.dumps(payload, ensure_ascii=False))
    finally:
        await close_async_redis(r)


async def get_json_cache(key: str, db: int = 2):
    if settings.ATP_LOCAL_MODE:
        return None
    r = get_async_redis(db)
    try:
        value = await r.get(key)
        return json.loads(value) if value else None
    finally:
        await close_async_redis(r)


async def set_json_cache(key: str, value, ttl_seconds: int = 300, db: int = 2) -> None:
    if settings.ATP_LOCAL_MODE:
        return
    r = get_async_redis(db)
    try:
        await r.set(key, json.dumps(value, ensure_ascii=False), ex=ttl_seconds)
    finally:
        await close_async_redis(r)


async def delete_json_cache(key: str, db: int = 2) -> None:
    if settings.ATP_LOCAL_MODE:
        return
    r = get_async_redis(db)
    try:
        await r.delete(key)
    finally:
        await close_async_redis(r)


async def delete_json_cache_pattern(pattern: str, db: int = 2) -> None:
    if settings.ATP_LOCAL_MODE:
        return
    r = get_async_redis(db)
    try:
        keys = [key async for key in r.scan_iter(match=pattern)]
        if keys:
            await r.delete(*keys)
    finally:
        await close_async_redis(r)


async def get_json_cache_many(keys: list[str], db: int = 2) -> list:
    """批量读缓存，避免列表接口逐条 GET。"""
    if settings.ATP_LOCAL_MODE or not keys:
        return [None] * len(keys)
    r = get_async_redis(db)
    try:
        values = await r.mget(keys)
        return [json.loads(value) if value else None for value in values]
    finally:
        await close_async_redis(r)


async def set_json_cache_many(items: dict[str, object], ttl_seconds: int = 300, db: int = 2) -> None:
    """批量写缓存（单次 pipeline），避免列表接口逐条 SET。"""
    if settings.ATP_LOCAL_MODE or not items:
        return
    r = get_async_redis(db)
    try:
        pipe = r.pipeline()
        for key, value in items.items():
            pipe.set(key, json.dumps(value, ensure_ascii=False), ex=ttl_seconds)
        await pipe.execute()
    finally:
        await close_async_redis(r)
