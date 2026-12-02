from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin


class Environment(Base, TimestampMixin):
    __tablename__ = "environments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    base_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    web_base_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    auth_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    auth_cache_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    auth_cache_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)

    variables: Mapped[list["EnvVariable"]] = relationship(back_populates="environment", cascade="all, delete-orphan")


class EnvVariable(Base, TimestampMixin):
    __tablename__ = "env_variables"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    env_id: Mapped[int] = mapped_column(ForeignKey("environments.id", ondelete="CASCADE"), nullable=False)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[str] = mapped_column(Text, default="")
    is_secret: Mapped[bool] = mapped_column(default=False)  # 敏感值在响应中脱敏

    environment: Mapped["Environment"] = relationship(back_populates="variables")
