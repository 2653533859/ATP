import enum
from sqlalchemy import (
    String,
    Text,
    Integer,
    Enum,
    DateTime,
    ForeignKey,
    Table,
    Column,
    JSON,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from datetime import datetime
from app.models.base import Base, TimestampMixin


class DeviceStatus(str, enum.Enum):
    online = "online"
    offline = "offline"
    busy = "busy"  # 正在执行测试


device_group_members = Table(
    "device_group_members",
    Base.metadata,
    Column("group_id", ForeignKey("device_groups.id", ondelete="CASCADE"), primary_key=True),
    Column("device_id", ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True),
)


class DeviceGroup(Base, TimestampMixin):
    __tablename__ = "device_groups"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    devices: Mapped[list["Device"]] = relationship(secondary=device_group_members, lazy="selectin")


class Device(Base, TimestampMixin):
    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("worker_id", "serial", name="uq_devices_worker_id_serial"),
        Index(
            "uq_devices_unclaimed_serial",
            "serial",
            unique=True,
            postgresql_where=text("worker_id IS NULL"),
            sqlite_where=text("worker_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    serial: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    worker_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    worker_hostname: Mapped[str | None] = mapped_column(String(128), nullable=True)
    client_id: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True)
    connection_mode: Mapped[str] = mapped_column(
        String(32), default="server_local", server_default="server_local", nullable=False
    )
    name: Mapped[str | None] = mapped_column(String(128))
    model: Mapped[str | None] = mapped_column(String(128))
    brand: Mapped[str | None] = mapped_column(String(64))
    os_version: Mapped[str | None] = mapped_column(String(32))
    sdk_version: Mapped[str | None] = mapped_column(String(16))
    resolution: Mapped[str | None] = mapped_column(String(32))  # e.g. "1080x1920"
    status: Mapped[DeviceStatus] = mapped_column(Enum(DeviceStatus), default=DeviceStatus.offline)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    port: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DevicePackageSnapshot(Base, TimestampMixin):
    """设备已安装应用包名的读取快照，保留历史供页面秒开与追溯。"""

    __tablename__ = "device_package_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True, nullable=False)
    serial: Mapped[str] = mapped_column(String(128), nullable=False)
    current_package: Mapped[str | None] = mapped_column(String(128))
    current_activity: Mapped[str | None] = mapped_column(String(256))
    packages: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="manual", nullable=False)
    triggered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    device = relationship("Device")


class DeviceLease(Base):
    """数据库级设备租约，保证同一设备同一时刻最多被一个执行占用。"""

    __tablename__ = "device_leases"
    # 与迁移 0047 一致：lease_token 是唯一约束 + 一个普通索引（不是唯一索引）
    __table_args__ = (Index("ix_device_leases_lease_token", "lease_token"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), unique=True, nullable=False)
    lease_token: Mapped[str] = mapped_column(String(96), unique=True, nullable=False)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    owner_label: Mapped[str] = mapped_column(String(128), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    device = relationship("Device")
    owner = relationship("User")
