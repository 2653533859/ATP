"""Portable day, Monday-based week and calendar month grouping for run statistics."""

from typing import Any

from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.functions import FunctionElement


class _BeijingTime(FunctionElement):
    inherit_cache = True


@compiles(_BeijingTime)
def _compile_beijing_time(element: _BeijingTime, compiler: Any, **kw: Any) -> str:
    col_sql = compiler.process(list(element.clauses)[0], **kw)
    # created_at 是 timestamptz，先转北京时间再取日期，避免依赖 PostgreSQL 会话时区。
    return f"({col_sql} AT TIME ZONE 'Asia/Shanghai')"


@compiles(_BeijingTime, "sqlite")
def _compile_beijing_time_sqlite(element: _BeijingTime, compiler: Any, **kw: Any) -> str:
    col_sql = compiler.process(list(element.clauses)[0], **kw)
    # SQLite 存储 UTC 无时区时间。截去秒以下精度，防止 59.999999 被日期函数进位到次日。
    return f"datetime(substr({col_sql}, 1, 19), '+8 hours')"


class _DailyDateBucket(FunctionElement):
    inherit_cache = True


class _WeeklyDateBucket(FunctionElement):
    inherit_cache = True


class _MonthlyDateBucket(FunctionElement):
    inherit_cache = True


@compiles(_MonthlyDateBucket)
def _compile_monthly_default(element: _MonthlyDateBucket, compiler: Any, **kw: Any) -> str:
    col_sql = compiler.process(list(element.clauses)[0], **kw)
    return f"date_trunc('month', {col_sql})"


@compiles(_MonthlyDateBucket, "sqlite")
def _compile_monthly_sqlite(element: _MonthlyDateBucket, compiler: Any, **kw: Any) -> str:
    col_sql = compiler.process(list(element.clauses)[0], **kw)
    return f"date({col_sql}, 'start of month')"


@compiles(_DailyDateBucket)
def _compile_daily_default(element: _DailyDateBucket, compiler: Any, **kw: Any) -> str:
    col_sql = compiler.process(list(element.clauses)[0], **kw)
    return f"CAST({col_sql} AS DATE)"


@compiles(_WeeklyDateBucket)
def _compile_weekly_default(element: _WeeklyDateBucket, compiler: Any, **kw: Any) -> str:
    col_sql = compiler.process(list(element.clauses)[0], **kw)
    return f"date_trunc('week', {col_sql})"


@compiles(_DailyDateBucket, "sqlite")
def _compile_daily_sqlite(element: _DailyDateBucket, compiler: Any, **kw: Any) -> str:
    col_sql = compiler.process(list(element.clauses)[0], **kw)
    return f"date({col_sql})"


@compiles(_WeeklyDateBucket, "sqlite")
def _compile_weekly_sqlite(element: _WeeklyDateBucket, compiler: Any, **kw: Any) -> str:
    col_sql = compiler.process(list(element.clauses)[0], **kw)
    # SQLite weekday 0 moves to Sunday; subtract six days for Monday.
    return f"date({col_sql}, 'weekday 0', '-6 days')"


def date_bucket(created_at_column: Any, aggregate: str, *, beijing_time: bool = False) -> FunctionElement:
    if beijing_time:
        created_at_column = _BeijingTime(created_at_column)
    if aggregate == "monthly":
        return _MonthlyDateBucket(created_at_column)
    if aggregate == "weekly":
        return _WeeklyDateBucket(created_at_column)
    return _DailyDateBucket(created_at_column)
