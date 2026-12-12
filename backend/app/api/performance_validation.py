"""将压测服务的校验错误转换为 API 响应。"""

from collections.abc import Awaitable, Callable
from typing import ParamSpec, TypeVar

from fastapi import HTTPException

from app.services import performance_validation as validation

P = ParamSpec("P")
T = TypeVar("T")


def checked(fn: Callable[P, T]) -> Callable[P, T]:
    def call(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return fn(*args, **kwargs)
        except validation.PerformanceValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return call


def checked_async(fn: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    async def call(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return await fn(*args, **kwargs)
        except validation.PerformanceValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return call


prepare_performance_run = checked_async(validation.prepare_performance_run)
resolve_performance_node = checked_async(validation.resolve_performance_node)
resolve_performance_dataset = checked_async(validation.resolve_performance_dataset)
validate_environment_overrides = checked(validation.validate_environment_overrides)
validate_performance_options = checked(validation.validate_performance_options)
