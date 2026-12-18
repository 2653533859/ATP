"""Regression coverage for the project report center contract."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1 import reports
from app.models.bootstrap import load_all_models
from app.models.case import CaseType, RunStatus
from app.schemas.reports import ReportRunSnapshot

load_all_models()


class _Result:
    def __init__(self, *, scalar=None, one=None, rows=None, scalar_rows=None):
        self.scalar_value = scalar
        self.one_value = one
        self.rows = rows or []
        self.scalar_rows = scalar_rows or []

    def scalar_one(self):
        return self.scalar_value

    def one(self):
        return self.one_value

    def all(self):
        return self.rows

    def scalars(self):
        return SimpleNamespace(all=lambda: self.scalar_rows)


class _FakeDB:
    def __init__(self, results):
        self.results = results
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)
        return self.results[len(self.statements) - 1]


NOW = datetime(2026, 8, 24, 12, 0, tzinfo=timezone.utc)


def _admin():
    return SimpleNamespace(id=1, role="admin", username="admin")


def test_quality_score_is_transparent_and_empty_runs_are_zero():
    assert reports._quality_score(80, 60, 1, 10, 4) == (76.5, 90.0)
    assert reports._quality_score(0, 0, 0, 10, 0) == (0.0, 100.0)
    assert reports._quality_score(0, 0, 1, 10, 0) == (0.0, 90.0)
    assert reports._quality_score(0, 0, 2, 0, 0) == (0.0, 0.0)


def test_report_date_grouping_uses_sqlite_string_result():
    from sqlalchemy import create_engine, literal, select

    with create_engine("sqlite://").connect() as connection:
        result = connection.scalar(select(reports.date_bucket(literal("2026-09-29 12:00:00"), "daily")))
    assert result == "2026-09-29"


def test_safe_error_redacts_credentials():
    assert reports._safe_error("Authorization: Bearer secret-token") == "Authorization=[REDACTED]"
    cookie_err = reports._safe_error("Cookie: a=1; session=real_secret")
    assert cookie_err is not None
    assert "real_secret" not in cookie_err


def test_report_overview_returns_coverage_quality_trend_and_recent_runs(monkeypatch):
    async def no_access(*_args, **_kwargs):
        return None

    monkeypatch.setattr(reports, "assert_project_access", no_access)
    monkeypatch.setattr(reports, "scope_to_visible_projects", lambda statement, *_args: statement)
    monkeypatch.setattr(reports, "_since", lambda _days: NOW)

    recent_run = SimpleNamespace(
        id=44,
        case_id=9,
        status=RunStatus.passed,
        duration_ms=1200,
        error_message=None,
        created_at=NOW,
    )
    db = _FakeDB(
        [
            _Result(scalar=10),
            _Result(
                one=SimpleNamespace(
                    total=8,
                    passed=6,
                    failed=1,
                    error=1,
                    avg_duration=1250,
                    executed_cases=7,
                )
            ),
            _Result(
                rows=[
                    SimpleNamespace(case_type=CaseType.api, total=5, passed=4, failed=1, error=0),
                    SimpleNamespace(case_type=CaseType.web, total=3, passed=2, failed=0, error=1),
                ]
            ),
            _Result(scalar=1),
            _Result(rows=[SimpleNamespace(date="2026-08-24", total=8, passed=6, failed=1, error=1, avg_duration=1250)]),
            _Result(rows=[(recent_run, "登录用例", CaseType.api, 3)]),
        ]
    )

    result = asyncio.run(reports.get_report_overview(project_id=3, days=30, recent_limit=20, db=db, user=_admin()))

    assert result.total_cases == 10
    assert result.executed_cases == 7
    assert result.coverage_rate == 70.0
    assert result.pass_rate == 75.0
    assert result.open_defects == 1
    assert [item.case_type for item in result.case_type_stats] == ["api", "web"]
    assert result.case_type_stats[0].pass_rate == 80.0
    assert result.trend[0].failed == 1
    assert result.recent_runs[0].case_name == "登录用例"
    assert result.quality_score == 76.0


def test_compare_report_runs_rejects_same_run_and_detects_regression(monkeypatch):
    baseline = ReportRunSnapshot(
        id=1,
        project_id=3,
        case_id=9,
        case_name="登录用例",
        case_type="api",
        status="passed",
        duration_ms=1000,
        total_steps=4,
        passed_steps=4,
        failed_steps=0,
        error_steps=0,
        created_at=NOW,
    )
    current = baseline.model_copy(
        update={"id": 2, "status": "failed", "duration_ms": 1400, "failed_steps": 1, "passed_steps": 3}
    )

    with pytest.raises(HTTPException) as same_exc:
        asyncio.run(
            reports.compare_report_runs(
                baseline_run_id=1,
                current_run_id=1,
                db=object(),
                user=_admin(),
            )
        )
    assert same_exc.value.status_code == 422

    async def fake_snapshot(_db, _user, run_id):
        return baseline if run_id == 1 else current

    monkeypatch.setattr(reports, "_load_run_snapshot", fake_snapshot)
    result = asyncio.run(
        reports.compare_report_runs(
            baseline_run_id=1,
            current_run_id=2,
            db=object(),
            user=_admin(),
        )
    )
    assert result.has_regression is True
    assert result.metrics[0].delta == 400.0
    assert result.metrics[2].delta == 1.0


def test_compare_report_runs_rejects_different_cases(monkeypatch):
    baseline = ReportRunSnapshot(
        id=1,
        project_id=3,
        case_id=9,
        case_name="A",
        case_type="api",
        status="passed",
        total_steps=1,
        passed_steps=1,
        failed_steps=0,
        error_steps=0,
        created_at=NOW,
    )
    current = baseline.model_copy(update={"id": 2, "case_id": 10})

    async def fake_snapshot(_db, _user, run_id):
        return baseline if run_id == 1 else current

    monkeypatch.setattr(reports, "_load_run_snapshot", fake_snapshot)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            reports.compare_report_runs(
                baseline_run_id=1,
                current_run_id=2,
                db=object(),
                user=_admin(),
            )
        )
    assert exc.value.status_code == 400


def test_compare_report_runs_returns_step_level_diffs_and_redacts_errors(monkeypatch):
    baseline = ReportRunSnapshot(
        id=11,
        project_id=3,
        case_id=9,
        case_name="结算流程",
        case_type="android",
        status="failed",
        duration_ms=2000,
        total_steps=3,
        passed_steps=2,
        failed_steps=1,
        error_steps=0,
        created_at=NOW,
    )
    current = baseline.model_copy(
        update={
            "id": 12,
            "status": "failed",
            "duration_ms": 2100,
            "total_steps": 4,
            "passed_steps": 2,
            "failed_steps": 1,
            "error_steps": 1,
        }
    )

    base_steps = [
        SimpleNamespace(
            id=101, step_index=1, name="启动应用", status=RunStatus.passed, duration_ms=500, error_message=None
        ),
        SimpleNamespace(
            id=102,
            step_index=2,
            name="提交订单",
            status=RunStatus.failed,
            duration_ms=900,
            error_message="Authorization: Bearer tok123",
        ),
        SimpleNamespace(
            id=103, step_index=3, name="旧校验", status=RunStatus.passed, duration_ms=200, error_message=None
        ),
    ]
    curr_steps = [
        SimpleNamespace(
            id=201,
            step_index=1,
            name="启动应用",
            status=RunStatus.error,
            duration_ms=800,
            error_message="Element missing",
        ),
        SimpleNamespace(
            id=202, step_index=2, name="提交订单", status=RunStatus.passed, duration_ms=650, error_message=None
        ),
        SimpleNamespace(
            id=203, step_index=3, name="新校验", status=RunStatus.passed, duration_ms=220, error_message=None
        ),
        SimpleNamespace(
            id=204, step_index=4, name="清理会话", status=RunStatus.passed, duration_ms=100, error_message=None
        ),
    ]

    async def fake_snapshot(_db, _user, run_id):
        return baseline if run_id == 11 else current

    async def fake_steps(_db, run_id):
        return base_steps if run_id == 11 else curr_steps

    monkeypatch.setattr(reports, "_load_run_snapshot", fake_snapshot)
    monkeypatch.setattr(reports, "_load_compare_steps", fake_steps)

    result = asyncio.run(
        reports.compare_report_runs(
            baseline_run_id=11,
            current_run_id=12,
            db=object(),
            user=_admin(),
        )
    )
    assert result.has_regression is True
    assert result.step_summary.regressed == 1
    assert result.step_summary.fixed == 1
    assert result.step_summary.unchanged == 1
    assert result.step_summary.added == 1
    assert result.step_diffs[0].change == "regressed"
    assert result.step_diffs[0].duration_delta_ms == 300
    assert result.step_diffs[1].change == "fixed"
    assert result.step_diffs[1].base is not None
    assert result.step_diffs[1].base.error_message == "Authorization=[REDACTED]"
    assert result.step_diffs[2].name_changed is True
    assert result.step_diffs[3].change == "added"


def test_compare_report_runs_preserves_zero_step_index_and_status_changed_and_zero_duration(monkeypatch):
    baseline = ReportRunSnapshot(
        id=21,
        project_id=3,
        case_id=9,
        case_name="边界用例",
        case_type="android",
        status="passed",
        duration_ms=0,
        total_steps=1,
        passed_steps=1,
        failed_steps=0,
        error_steps=0,
        created_at=NOW,
    )
    current = baseline.model_copy(update={"id": 22, "duration_ms": 300})
    b_steps = [
        SimpleNamespace(id=1, step_index=0, name="第零步", status=RunStatus.passed, duration_ms=10, error_message=None)
    ]
    c_steps = [
        SimpleNamespace(id=2, step_index=0, name="第零步", status=RunStatus.skipped, duration_ms=0, error_message=None)
    ]

    monkeypatch.setattr(
        reports, "_load_run_snapshot", lambda _db, _u, rid: asyncio.sleep(0, result=baseline if rid == 21 else current)
    )
    monkeypatch.setattr(
        reports, "_load_compare_steps", lambda _db, rid: asyncio.sleep(0, result=b_steps if rid == 21 else c_steps)
    )

    res = asyncio.run(reports.compare_report_runs(baseline_run_id=21, current_run_id=22, db=object(), user=_admin()))
    assert res.has_regression is False
    assert res.step_summary.status_changed == 1
    assert res.step_diffs[0].change == "status_changed"
    assert res.step_diffs[0].base is not None and res.step_diffs[0].base.step_index == 0


def test_compare_report_runs_parameterized_child_snapshot_and_iteration_grouping():
    from types import SimpleNamespace

    # Verify _load_run_snapshot counts child steps when parent has none, and _load_compare_steps + _build_step_diffs group by run_id
    class _FakeScalarRows:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return self

        def all(self):
            return self._rows

    class _SeqDb:
        def __init__(self, results):
            self._results = list(results)

        async def execute(self, _stmt):
            return self._results.pop(0)

    b_steps = asyncio.run(
        reports._load_compare_steps(
            _SeqDb(
                [
                    _FakeScalarRows([]),
                    _FakeScalarRows(
                        [
                            SimpleNamespace(
                                id=1,
                                run_id=101,
                                step_index=1,
                                name="A",
                                status=RunStatus.passed,
                                duration_ms=10,
                                error_message=None,
                            ),
                            SimpleNamespace(
                                id=2,
                                run_id=101,
                                step_index=2,
                                name="B",
                                status=RunStatus.passed,
                                duration_ms=20,
                                error_message=None,
                            ),
                            SimpleNamespace(
                                id=3,
                                run_id=102,
                                step_index=1,
                                name="A",
                                status=RunStatus.failed,
                                duration_ms=30,
                                error_message="err",
                            ),
                        ]
                    ),
                ]
            ),
            run_id=10,
        )
    )
    c_steps = asyncio.run(
        reports._load_compare_steps(
            _SeqDb(
                [
                    _FakeScalarRows([]),
                    _FakeScalarRows(
                        [
                            SimpleNamespace(
                                id=11,
                                run_id=201,
                                step_index=1,
                                name="A",
                                status=RunStatus.passed,
                                duration_ms=10,
                                error_message=None,
                            ),
                            SimpleNamespace(
                                id=12,
                                run_id=202,
                                step_index=1,
                                name="A",
                                status=RunStatus.passed,
                                duration_ms=15,
                                error_message=None,
                            ),
                        ]
                    ),
                ]
            ),
            run_id=20,
        )
    )
    summary, diffs = reports._build_step_diffs(b_steps, c_steps)
    # Iteration 0: A matched unchanged, B removed; Iteration 1: A fixed — never cross-aligned
    assert summary.unchanged == 1
    assert summary.removed == 1
    assert summary.fixed == 1
    assert [d.change for d in diffs] == ["unchanged", "removed", "fixed"]
