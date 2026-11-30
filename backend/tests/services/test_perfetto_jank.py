"""Unit tests for Perfetto jank analysis, AI diagnosis, and NL2Android-steps generator."""

import asyncio
from types import SimpleNamespace

from app.schemas.ai_case import AIAndroidStepsGenerateIn
from app.services.ai_case import android_steps_generator
from app.services.mobile_special import jank_ai_service, jank_analyzer, perfetto_tracer


def test_perfetto_config_includes_frametimeline_when_supported():
    cfg_ft = perfetto_tracer.build_perfetto_trace_config(
        "com.demo.app", frame_timeline_supported=True, duration_ms=10000
    )
    assert "android.surfaceflinger.frametimeline" in cfg_ft
    assert 'atrace_apps: "com.demo.app"' in cfg_ft
    assert "duration_ms: 10000" in cfg_ft

    cfg_no_ft = perfetto_tracer.build_perfetto_trace_config("com.demo.app", frame_timeline_supported=False)
    assert "android.surfaceflinger.frametimeline" not in cfg_no_ft


def test_jank_analyzer_loaded_trace_and_fallback():
    class FakeRow:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class FakeTp:
        def query(self, sql: str):
            if "sqlite_master" in sql:
                return [FakeRow(c=1)]
            if "actual_frame_timeline_slice" in sql:
                return [FakeRow(total_frames=100, jank_frames=12, max_frame_ms=92.5, avg_frame_ms=16.8, span_sec=2.0)]
            if "FROM sched" in sql:
                return [FakeRow(thread_name="RenderThread", running_ms=650.0, max_slice_ms=42.0, sched_slices=18)]
            if "FROM slice" in sql:
                return [
                    FakeRow(
                        thread_name="main", slice_name="Choreographer#doFrame", total_ms=320.5, max_ms=55.0, count=9
                    )
                ]
            return []

    res = jank_analyzer.analyze_loaded_trace(FakeTp(), "com.demo.app")
    assert res["status"] == "ANALYZED"
    assert res["analysis"]["frame_stats"]["jank_rate"] == 12.0
    assert res["analysis"]["frame_stats"]["effective_fps"] == 50.0
    assert len(res["analysis"]["suspected_causes"]) >= 2

    fb = jank_analyzer.build_gfxinfo_fallback_analysis(
        {"avg_fps": 55.2, "total_jank_count": 4},
        [{"metric_type": "fps", "metric_value": 55.2}, {"metric_type": "fps", "metric_value": 54.0}],
    )
    assert fb["status"] == "GFXINFO_FALLBACK"
    assert fb["analysis"]["frame_stats"]["effective_fps"] == 55.2


def test_jank_ai_summary_uses_cache_and_severity_bounds():
    jank_ai_service._jank_ai_cache.clear()
    payload = {
        "analysis": {
            "frame_stats": {"jank_rate": 1.5, "effective_fps": 58.5, "max_frame_ms": 22.0, "jank_frames": 2},
            "top_busy_threads": [],
            "hot_slices": [],
            "suspected_causes": [],
        }
    }
    first = asyncio.run(
        jank_ai_service.generate_jank_ai_summary(
            package_name="com.demo.app",
            device_info="Pixel 8",
            analysis_payload=payload,
            config=None,
            api_key="",
        )
    )
    assert first["source"] == "heuristic"
    assert first["cached"] is False
    assert first["severity_hint"]["level"] == "轻微波动"
    assert "### 现象摘要" in first["summary"]

    second = asyncio.run(
        jank_ai_service.generate_jank_ai_summary(
            package_name="com.demo.app",
            device_info="Pixel 8",
            analysis_payload=payload,
            config=None,
            api_key="",
        )
    )
    assert second["cached"] is True


def test_jank_ai_summary_passes_config_endpoint(monkeypatch):
    jank_ai_service._jank_ai_cache.clear()
    captured = {}

    async def fake_call_llm(req):
        captured["endpoint"] = req.endpoint
        captured["model_name"] = req.model_name
        return SimpleNamespace(text="### 现象摘要\n正常\n### 最可能原因\n-\n### 次要怀疑点\n-\n### 排查建议\n-")

    monkeypatch.setattr(jank_ai_service, "call_llm", fake_call_llm)
    cfg = SimpleNamespace(provider="openai", model_name="gpt-4o", endpoint="https://llm.example.test")
    res = asyncio.run(
        jank_ai_service.generate_jank_ai_summary(
            package_name="com.demo.llm",
            device_info="Pixel 8",
            analysis_payload={
                "analysis": {"frame_stats": {"jank_rate": 1.0, "effective_fps": 59.0, "max_frame_ms": 18.0}}
            },
            config=cfg,
            api_key="sk-test",
        )
    )
    assert res["source"] == "llm"
    assert captured == {"endpoint": "https://llm.example.test", "model_name": "gpt-4o"}


def test_nl2android_steps_heuristic_and_llm_normalization(monkeypatch):
    heuristic = asyncio.run(
        android_steps_generator.generate_android_lowcode_steps(
            AIAndroidStepsGenerateIn(
                project_id=1,
                prompt='打开应用，点击"登录"，输入"alice"，验证"首页"',
                app_package="com.demo.app",
            ),
            config=None,
            api_key="",
        )
    )
    assert heuristic.source == "heuristic"
    assert [s.action for s in heuristic.steps] == ["start_app", "click", "input", "assert_text"]
    assert heuristic.steps[0].params["package"] == "com.demo.app"
    assert heuristic.steps[1].params["text"] == "登录"

    captured = {}

    async def fake_llm(req):
        captured["endpoint"] = req.endpoint
        return SimpleNamespace(
            text='[{"action": "click", "name": "点提交", "params": {"text": "提交"}}, {"action": "unknown_bad", "params": {}}]'
        )

    monkeypatch.setattr(android_steps_generator, "call_llm", fake_llm)
    cfg = SimpleNamespace(provider="openai", model_name="gpt-4o", endpoint="https://llm.example.test")
    llm_res = asyncio.run(
        android_steps_generator.generate_android_lowcode_steps(
            AIAndroidStepsGenerateIn(project_id=1, prompt="点击提交按钮", app_package="com.demo.app"),
            config=cfg,
            api_key="sk-test",
        )
    )
    assert captured["endpoint"] == "https://llm.example.test"
    assert llm_res.source == "llm"
    assert len(llm_res.steps) == 1
    assert llm_res.steps[0].action == "click"
    assert len(llm_res.warnings) == 1


def test_jank_ai_fallback_does_not_poison_llm_cache_and_nl2steps_preserves_newlines(monkeypatch):
    import pytest
    from app.api.v1 import mobile_special
    from app.models.user_project import ProjectRole

    jank_ai_service._jank_ai_cache.clear()
    call_count = 0

    async def flaky_llm(_req):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise RuntimeError("transient timeout")
        return SimpleNamespace(text="### 现象摘要\n恢复正常\n### 最可能原因\n-\n### 次要怀疑点\n-\n### 排查建议\n-")

    monkeypatch.setattr(jank_ai_service, "call_llm", flaky_llm)
    cfg = SimpleNamespace(provider="openai", model_name="gpt-4o", endpoint=None, enabled=True, default_params={})
    payload = {"analysis": {"frame_stats": {"jank_rate": 2.0, "effective_fps": 57.0, "max_frame_ms": 24.0}}}

    first = asyncio.run(
        jank_ai_service.generate_jank_ai_summary(
            package_name="com.demo.retry",
            device_info="Pixel 8",
            analysis_payload=payload,
            config=cfg,
            api_key="sk-test",
        )
    )
    assert first["source"] == "heuristic"
    assert first["cached"] is False

    second = asyncio.run(
        jank_ai_service.generate_jank_ai_summary(
            package_name="com.demo.retry",
            device_info="Pixel 8",
            analysis_payload=payload,
            config=cfg,
            api_key="sk-test",
        )
    )
    assert second["source"] == "llm"
    assert call_count == 2

    # Perfetto pbtx rejects quote/newline injection; jank_analyzer escapes LIKE wildcards & computes max_frame_ms
    with pytest.raises(ValueError):
        perfetto_tracer.build_perfetto_trace_config('com.demo"\ninject', frame_timeline_supported=False)
    assert "ESCAPE" in jank_analyzer._process_filter("com.demo_100%")
    assert jank_analyzer._process_filter("") == "1=1"
    fb = jank_analyzer.build_gfxinfo_fallback_analysis(
        {"avg_fps": 50.0, "total_jank_count": 2}, [{"metric_type": "fps", "metric_value": 50.0}]
    )
    assert fb["analysis"]["frame_stats"]["max_frame_ms"] == 20.0

    # NL2Steps preserves newlines & doesn't break compound words containing `再`
    multiline = asyncio.run(
        android_steps_generator.generate_android_lowcode_steps(
            AIAndroidStepsGenerateIn(
                project_id=1,
                prompt='打开应用\n点击"再次尝试"\n验证"首页"',
                app_package="com.demo.app",
                strict_replay=True,
            ),
            config=None,
            api_key="",
        )
    )
    assert [s.action for s in multiline.steps] == ["start_app", "click", "assert_text"]
    assert multiline.steps[1].params["text"] == "再次尝试"

    # mobile_special POST analysis endpoints enforce ProjectRole.editor
    roles_checked = []

    async def deny_viewer(_db, _user, _run_id, min_role=ProjectRole.viewer, **_kw):
        roles_checked.append(min_role)
        raise RuntimeError("checked")

    monkeypatch.setattr(mobile_special, "_get_run_with_access", deny_viewer)
    for endpoint in (mobile_special.analyze_run_perfetto, mobile_special.generate_run_jank_ai_summary):
        with pytest.raises(RuntimeError):
            asyncio.run(endpoint(run_id=1, db=SimpleNamespace(), user=SimpleNamespace(id=1)))
    assert roles_checked == [ProjectRole.editor, ProjectRole.editor]


def test_governance_limits_strict_parity_views_and_perfetto_cancel(monkeypatch, tmp_path):
    import threading
    import pytest
    from pydantic import ValidationError

    # 1. Jank AI cache key differentiates default_params & enforces daily limit + fallback_enabled=False
    jank_ai_service._jank_ai_cache.clear()
    payload = {"analysis": {"frame_stats": {"jank_rate": 3.0, "effective_fps": 56.0, "max_frame_ms": 30.0}}}
    cfg_a = SimpleNamespace(
        provider="openai", model_name="gpt-4o", endpoint=None, enabled=True, default_params={"temperature": 0.1}
    )
    cfg_b = SimpleNamespace(
        provider="openai", model_name="gpt-4o", endpoint=None, enabled=True, default_params={"temperature": 0.9}
    )
    assert jank_ai_service._build_cache_key("p", "d", payload, cfg_a) != jank_ai_service._build_cache_key(
        "p", "d", payload, cfg_b
    )

    monkeypatch.setattr(jank_ai_service, "check_and_incr_daily_limit", lambda **_kw: asyncio.sleep(0, result=False))
    cfg_strict_gov = SimpleNamespace(
        provider="openai",
        model_name="gpt-4o",
        endpoint=None,
        enabled=True,
        default_params={"fallback_enabled": False},
    )
    with pytest.raises(ValueError):
        asyncio.run(
            jank_ai_service.generate_jank_ai_summary(
                package_name="com.demo.app",
                device_info="Pixel",
                analysis_payload=payload,
                config=cfg_strict_gov,
                api_key="sk",
            )
        )

    # 2. AIAndroidStepsGenerateIn validates app_package & strict_replay flags input missing resourceId / long_click
    with pytest.raises(ValidationError):
        AIAndroidStepsGenerateIn(project_id=1, prompt="点击登录", app_package="not a package")

    strict_res = asyncio.run(
        android_steps_generator.generate_android_lowcode_steps(
            AIAndroidStepsGenerateIn(
                project_id=1, prompt='输入"alice"', app_package="com.demo.app", strict_replay=True
            ),
            config=None,
            api_key="",
        )
    )
    assert any("resourceId" in w for w in strict_res.warnings)

    monkeypatch.setattr(
        android_steps_generator, "check_and_incr_daily_limit", lambda **_kw: asyncio.sleep(0, result=False)
    )
    with pytest.raises(ValueError):
        asyncio.run(
            android_steps_generator.generate_android_lowcode_steps(
                AIAndroidStepsGenerateIn(project_id=1, prompt="点击提交"),
                config=cfg_strict_gov,
                api_key="sk",
            )
        )

    # 3. jank_analyzer._table_exists checks both table and view
    seen_sql = []

    class FakeViewTp:
        def query(self, sql: str):
            seen_sql.append(sql)
            return [SimpleNamespace(c=1)]

    assert jank_analyzer._table_exists(FakeViewTp(), "actual_frame_timeline_slice") is True
    assert "type IN ('table', 'view')" in seen_sql[0]

    # 4. perfetto_tracer cleans temp files & terminates cleanly when cancelled via cancel_event
    ev = threading.Event()
    calls = []

    def fake_run_adb(_serial, *args, **_kw):
        calls.append(args)
        if len(args) >= 2 and args[1] == "perfetto":
            ev.set()
            return False, "cancelled"
        return True, ""

    monkeypatch.setattr(perfetto_tracer, "_run_adb", fake_run_adb)
    trace_path, err = perfetto_tracer.capture_perfetto_trace_sync(
        "SER-1",
        "com.demo.app",
        run_id=77,
        duration_seconds=5,
        cancel_event=ev,
    )
    assert trace_path is None
    assert "取消" in (err or "")
    assert any("pkill" in c for c in calls)
