"""Visual compatibility page-set models for cross-device screenshot matrix testing."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class CompatPageSet(Base, TimestampMixin):
    __tablename__ = "compat_page_sets"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    app_package: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    pages_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    device_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    baseline_device_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    runs: Mapped[list["CompatVisualRun"]] = relationship(
        back_populates="page_set",
        cascade="all, delete-orphan",
    )


class CompatVisualRun(Base, TimestampMixin):
    __tablename__ = "compat_visual_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    page_set_id: Mapped[int] = mapped_column(
        ForeignKey("compat_page_sets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    baseline_device_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    device_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    summary_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    page_set: Mapped["CompatPageSet"] = relationship(back_populates="runs")
    results: Mapped[list["CompatPageResult"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
    )


class CompatPageResult(Base, TimestampMixin):
    __tablename__ = "compat_page_results"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("compat_visual_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    device_serial: Mapped[str] = mapped_column(String(128), nullable=False)
    device_label: Mapped[str] = mapped_column(String(128), nullable=False)
    page_key: Mapped[str] = mapped_column(String(128), nullable=False)
    page_title: Mapped[str] = mapped_column(String(256), nullable=False)
    screenshot_object: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    diff_object: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    diff_ratio: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    resolution: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PASS")
    reviewer_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    reviewer_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    run: Mapped["CompatVisualRun"] = relationship(back_populates="results")
