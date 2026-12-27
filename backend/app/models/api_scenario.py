"""独立 API 场景，与普通接口用例分开存储。"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ApiScenario(Base, TimestampMixin):
    __tablename__ = "api_scenarios"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_api_scenarios_version"),
        Index("ix_api_scenarios_project_updated", "project_id", "updated_at"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    module_id: Mapped[int | None] = mapped_column(ForeignKey("modules.id", ondelete="SET NULL"))
    env_id: Mapped[int | None] = mapped_column(ForeignKey("environments.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    version: Mapped[int] = mapped_column(default=1, server_default="1")
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)


class ApiScenarioRun(Base):
    __tablename__ = "api_scenario_runs"
    __table_args__ = (Index("ix_api_scenario_runs_latest", "scenario_id", "scenario_version", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    scenario_id: Mapped[int] = mapped_column(ForeignKey("api_scenarios.id", ondelete="CASCADE"))
    scenario_version: Mapped[int]
    status: Mapped[str] = mapped_column(String(32))
    duration_ms: Mapped[int]
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
