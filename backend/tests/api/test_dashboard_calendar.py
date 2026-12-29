"""首页按北京时间划分今天、自然周和自然月，与数据库连接时区无关。"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine, literal, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.v1 import statistics
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.case import CaseType, RunStatus, TestCase as Case, TestRun as Run
from app.models.project import Module, Project
from app.models.user import UserRole


def test_overview_and_trends_cover_the_same_beijing_calendar_days(monkeypatch):
    class Clock(datetime):
        at = datetime(2026, 3, 1, 15, 59, 59, 999999, tzinfo=UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz)

    monkeypatch.setattr(statistics, "datetime", Clock)
    overview = statistics._build_stats_cache_key("overview", "project_id", "days")
    trend = statistics._build_stats_cache_key("pass-rate-trend", "project_id", "days", "aggregate")
    initial = [builder(days=7) for builder in (overview, trend)]
    assert statistics._since(1) == datetime(2026, 2, 28, 16, tzinfo=UTC)
    assert statistics._since(7) == datetime(2026, 2, 22, 16, tzinfo=UTC)

    Clock.at = datetime(2026, 3, 1, 16, tzinfo=UTC)
    assert statistics._since(1) == Clock.at
    assert statistics._since(7) == datetime(2026, 2, 23, 16, tzinfo=UTC)
    assert all(builder(days=7) != old for builder, old in zip((overview, trend), initial, strict=True))


@pytest.mark.parametrize(
    ("aggregate", "before", "after"),
    [
        ("daily", "2026-02-28", "2026-03-01"),
        ("monthly", "2026-02-01", "2026-03-01"),
        ("weekly", "2026-02-23", "2026-03-02"),
    ],
)
def test_dashboard_calendar_boundaries(aggregate, before, after):
    day = "2026-03-01" if aggregate == "weekly" else "2026-02-28"
    buckets = [
        statistics._resolve_date_col(literal(f"{day} {time}"), aggregate) for time in ("15:59:59.999999", "16:00:00")
    ]
    with create_engine("sqlite://").connect() as connection:
        assert connection.execute(select(*buckets)).one() == (before, after)
    sql = str(select(*buckets).compile(dialect=postgresql.dialect()))
    assert "Asia/Shanghai" in sql


@pytest.mark.asyncio
async def test_pass_rate_counts_all_44_runs_in_beijing_day_and_separates_old_cache(monkeypatch):
    load_all_models()
    read = AsyncMock(return_value=None)
    monkeypatch.setattr(statistics, "get_json_cache", read)
    monkeypatch.setattr(statistics, "set_json_cache", AsyncMock())

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 28, 4, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(statistics, "datetime", Clock)
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all, tables=[m.__table__ for m in (Project, Module, Case, Run)])
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            db.add(Project(id=124, name="项目", owner_id=1))
            db.add(Module(id=5, name="模块", project_id=124))
            db.add(
                Case(id=154, name="用例", case_type=CaseType.api, module_id=5, creator_id=1, case_code="A", summary="")
            )
            for run_id in range(427, 471):
                at = (
                    datetime(2026, 12, 27, 18, 23, 11, tzinfo=UTC)
                    if run_id < 446
                    else datetime(2026, 12, 28, 1, tzinfo=UTC)
                )
                status = RunStatus.failed if run_id == 443 else RunStatus.passed
                db.add(Run(id=run_id, case_id=154, triggered_by=1, status=status, created_at=at))
            for status in [RunStatus.running, RunStatus.pending, RunStatus.skipped, RunStatus.cancelled]:
                db.add(
                    Run(case_id=154, triggered_by=1, status=status, created_at=datetime(2026, 12, 28, 2, tzinfo=UTC))
                )
            # 北京时间 12 月 21 日 23:59:59 在滚动 168 小时内，但在最近 7 个自然日之外。
            db.add(
                Run(
                    case_id=154,
                    triggered_by=1,
                    status=RunStatus.failed,
                    created_at=datetime(2026, 12, 21, 15, 59, 59, tzinfo=UTC),
                )
            )
            await db.commit()
            trend = await statistics.get_pass_rate_trend(
                project_id=124,
                days=7,
                case_type=CaseType.api,
                aggregate="daily",
                db=db,
                _=SimpleNamespace(id=1, role=UserRole.admin),
            )
            assert [(day.date, day.total, day.total - day.passed) for day in trend] == [("2026-12-28", 44, 1)]
            assert "calendar=utc8-" in read.await_args.args[0]
            overview = await statistics.get_overview(
                project_id=124, days=7, case_type=CaseType.api, db=db, _=SimpleNamespace(id=1, role=UserRole.admin)
            )
            assert overview.total_runs == overview.recent_runs_7d == sum(day.total for day in trend)
    finally:
        await engine.dispose()
