import enum
from uuid import uuid4
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.project import Module  # noqa: F401


class CaseType(str, enum.Enum):
    api = "api"
    web = "web"
    android = "android"
    ios = "ios"
    graphql = "graphql"
    websocket = "websocket"
    grpc = "grpc"


class CaseStatus(str, enum.Enum):
    draft = "draft"
    active = "active"
    deprecated = "deprecated"


class RunStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    passed = "passed"
    failed = "failed"
    error = "error"
    skipped = "skipped"
    cancelled = "cancelled"


class TestCase(Base, TimestampMixin):
    __tablename__ = "test_cases"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    case_code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    summary: Mapped[str] = mapped_column(String(512), nullable=False)
    preconditions: Mapped[list[str]] = mapped_column(JSON, default=list)
    postconditions: Mapped[list[str]] = mapped_column(JSON, default=list)
    case_type: Mapped[CaseType] = mapped_column(Enum(CaseType), nullable=False)
    status: Mapped[CaseStatus] = mapped_column(Enum(CaseStatus), default=CaseStatus.draft)
    priority: Mapped[str] = mapped_column(String(8), default="P2", nullable=False)
    case_level: Mapped[str] = mapped_column(String(32), default="regression", nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    automation_status: Mapped[str] = mapped_column(String(32), default="auto", nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    module_id: Mapped[int] = mapped_column(ForeignKey("modules.id", ondelete="CASCADE"), nullable=False)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    review_comment: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    # P3.B MVP-B 参数化执行：绑定数据集后按行触发 N 次 child run
    dataset_id: Mapped[int | None] = mapped_column(ForeignKey("test_datasets.id", ondelete="SET NULL"), nullable=True)
    # AI/parameterized executions may pin an immutable dataset version. Null keeps legacy cases on current data.
    dataset_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    module: Mapped["Module"] = relationship(back_populates="cases")
    steps: Mapped[list["CaseStep"]] = relationship(
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="CaseStep.step_no",
    )
    runs: Mapped[list["TestRun"]] = relationship(back_populates="case", cascade="all, delete-orphan")
    snapshots: Mapped[list["CaseSnapshot"]] = relationship(
        back_populates="case",
        cascade="all, delete-orphan",
    )

    @property
    def is_ready_for_execution(self) -> bool:
        from app.core.case_readiness import execution_block_reason

        return execution_block_reason(self) is None

    @property
    def ai_generated(self) -> bool:
        """Whether this case was saved from the AI draft workflow."""
        return bool((self.config or {}).get("_ai_generated"))

    @property
    def script_status(self) -> str:
        """Expose script readiness without leaking the object-storage path."""
        if self.case_type not in {CaseType.web, CaseType.android, CaseType.ios}:
            return "not_applicable"
        return "generated" if (self.config or {}).get("script_path") else "missing"

    @property
    def step_count(self) -> int:
        """Return the count of configured execution steps."""
        steps = (self.config or {}).get("steps")
        if isinstance(steps, list):
            return len(steps)
        return 1 if (self.config or {}).get("url") else 0

    @property
    def is_scenario(self) -> bool:
        """Whether this case is a multi-step orchestrated scenario pipeline."""
        steps = (self.config or {}).get("steps")
        if isinstance(steps, list) and len(steps) > 1:
            return True
        return bool((self.config or {}).get("is_scenario") or (self.config or {}).get("scenario"))

    @property
    def case_mode(self) -> str:
        """Case paradigm: 'single' (atomic single-request/single-action) vs 'scenario' (multi-step pipeline)."""
        explicit = (self.config or {}).get("case_mode")
        if explicit in ("single", "scenario"):
            return explicit
        return "scenario" if self.is_scenario else "single"


class CaseStep(Base, TimestampMixin):
    __tablename__ = "case_steps"
    __table_args__ = (UniqueConstraint("case_id", "step_no", name="uq_case_steps_case_id_step_no"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False)
    step_no: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    test_data: Mapped[str | None] = mapped_column(Text)
    expected_result: Mapped[str | None] = mapped_column(Text)
    is_key_step: Mapped[bool] = mapped_column(Boolean, default=False)
    remarks: Mapped[str | None] = mapped_column(Text)

    case: Mapped["TestCase"] = relationship(back_populates="steps")


class TestRun(Base, TimestampMixin):
    __tablename__ = "test_runs"
    # 仅执行时显式读取，列表和详情无需加载加密配置。矩阵和数据集子运行沿用父快照。
    execution_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True, deferred=True)
    # 旧记录不回填，不能为历史消息推断执行身份。
    identity_token: Mapped[str | None] = mapped_column(String(32), default=lambda: uuid4().hex, nullable=True)
    # 仅编排器在向活跃子运行转发已核实的套件取消时设置，避免依赖可变的错误文案。
    suite_cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    __table_args__ = (
        Index("ix_test_runs_created_at", "created_at"),
        Index("ix_test_runs_case_id_status_created_at", "case_id", "status", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False)
    triggered_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(64), index=True)
    status: Mapped[RunStatus] = mapped_column(Enum(RunStatus), default=RunStatus.pending)
    environment: Mapped[str | None] = mapped_column(String(64))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    result_summary: Mapped[dict] = mapped_column(JSON, default=dict)

    # P3.B MVP-B 参数化执行：parent run（容器）+ 多个 child runs（实际跑）
    iteration_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    iteration_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    parent_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )

    case: Mapped["TestCase"] = relationship(back_populates="runs")
    steps: Mapped[list["StepResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class StepResult(Base, TimestampMixin):
    __tablename__ = "step_results"
    __table_args__ = (Index("ix_step_results_run_id", "run_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(256))
    status: Mapped[RunStatus] = mapped_column(Enum(RunStatus))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    request_data: Mapped[dict | None] = mapped_column(JSON)
    response_data: Mapped[dict | None] = mapped_column(JSON)
    screenshot_url: Mapped[str | None] = mapped_column(String(512))
    error_message: Mapped[str | None] = mapped_column(Text)

    # P3.A AI 自愈：异步诊断结果（项目未配 ai_llm_config 或 AI_HEALING_ENABLED=False 时全空）
    healing_suggestion: Mapped[str | None] = mapped_column(Text)
    healing_status: Mapped[str | None] = mapped_column(String(16))  # pending/done/failed/skipped
    healing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # iter3 用户反馈采纳/拒绝
    healing_feedback: Mapped[str | None] = mapped_column(String(16))  # adopted/rejected
    healing_feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    run: Mapped["TestRun"] = relationship(back_populates="steps")


class CaseSnapshot(Base, TimestampMixin):
    __tablename__ = "case_snapshots"
    __table_args__ = (UniqueConstraint("case_id", "version", name="uq_case_snapshots_case_id_version"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    snapshot_data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)

    case: Mapped["TestCase"] = relationship(back_populates="snapshots")
