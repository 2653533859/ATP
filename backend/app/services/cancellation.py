"""Redis-backed control signals for worker runs."""

from __future__ import annotations

import threading

import redis

from app.core.config import settings

_CANCEL_TTL_SECONDS = 3600
_POOL_LOCK = threading.Lock()
_CONTROL_POOLS: dict[tuple[str, float], redis.ConnectionPool] = {}


def _get_control_pool() -> redis.ConnectionPool:
    url = settings.redis_url(2)
    timeout = float(settings.REDIS_CONNECT_TIMEOUT_SECONDS)
    key = (url, timeout)
    with _POOL_LOCK:
        pool = _CONTROL_POOLS.get(key)
        if pool is None:
            pool = redis.ConnectionPool.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=timeout,
                socket_timeout=timeout,
            )
            _CONTROL_POOLS[key] = pool
        return pool


def create_control_client() -> redis.Redis:
    """Create a synchronous client backed by the shared control-plane ConnectionPool."""
    return redis.Redis(connection_pool=_get_control_pool())


class CancellationSignal:
    def __init__(self, domain: str) -> None:
        self.prefix = f"atp:{domain}:cancel:"

    def request_cancel(self, run_id: int) -> None:
        client = create_control_client()
        try:
            client.set(f"{self.prefix}{run_id}", "1", ex=_CANCEL_TTL_SECONDS)
        finally:
            client.close()

    def is_cancel_requested(self, run_id: int, *, client: redis.Redis | None = None) -> bool:
        owned_client = client is None
        active_client = create_control_client() if client is None else client
        try:
            return bool(active_client.get(f"{self.prefix}{run_id}"))
        except redis.RedisError:
            # A temporary Redis outage must not make a load test fail. The API
            # reports the outage when it cannot create the cancellation marker.
            return False
        finally:
            if owned_client:
                active_client.close()

    def clear_cancel_request(self, run_id: int, *, client: redis.Redis | None = None) -> None:
        owned_client = client is None
        active_client = create_control_client() if client is None else client
        try:
            active_client.delete(f"{self.prefix}{run_id}")
        except redis.RedisError:
            pass
        finally:
            if owned_client:
                active_client.close()
