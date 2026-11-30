"""Unit tests for Rolling H.264 ring recorder and cross-platform Android->iOS autofill."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

from app.services.ios_step_autofill import autofill_android_steps_to_ios, resolve_step_for_platform
from app.services.scrcpy_ring_recorder import RollingScrcpyRecorder


def test_rolling_recorder_preserves_sps_pps_and_keyframe_within_budget(tmp_path):
    rec = RollingScrcpyRecorder()
    serial = "EMU-ROLL-1"
    rec.start(serial, pre_roll_sec=10.0, max_bytes=2 * 1024 * 1024)

    sps = b"\x00\x00\x00\x01\x67\x42\x00\x1e"
    pps = b"\x00\x00\x00\x01\x68\xce\x38\x80"
    idr1 = b"\x00\x00\x00\x01\x65" + b"\xaa" * 64
    p1 = b"\x00\x00\x00\x01\x41" + b"\xbb" * 32
    idr2 = b"\x00\x00\x00\x01\x65" + b"\xcc" * 64
    p2 = b"\x00\x00\x00\x01\x41" + b"\xdd" * 32

    rec.record_chunk(serial, sps, now=100.0)
    rec.record_chunk(serial, pps, now=100.1)
    rec.record_chunk(serial, idr1, now=100.2)
    rec.record_chunk(serial, p1, now=105.0)
    rec.record_chunk(serial, idr2, now=112.0)
    rec.record_chunk(serial, p2, now=115.0)

    # At t=115s, p1 (105.0s) is still within 10s window so idr1 is retained to keep it decodable
    res_mid = rec.export_snapshot(serial, output_dir=str(tmp_path))
    assert res_mid.status == "captured"
    assert idr1 in Path(res_mid.file_path).read_bytes()

    # Advance to t=123s (cutoff=113s > idr2.ts=112s): old GOP (idr1 + p1) is evicted, sps/pps + idr2 preserved
    p3 = b"\x00\x00\x00\x01\x41" + b"\xee" * 32
    rec.record_chunk(serial, p3, now=123.0)

    res = rec.export_snapshot(serial, output_dir=str(tmp_path))
    assert res.status == "captured"
    exported = Path(res.file_path)
    assert exported.exists()
    raw = exported.read_bytes()
    assert sps in raw
    assert pps in raw
    assert idr2 in raw
    assert p3 in raw
    assert idr1 not in raw


def test_rolling_recorder_rejects_orphaned_p_frames_and_seeds_init_packets(tmp_path):
    rec = RollingScrcpyRecorder()
    rec.start("EMU-PONLY", pre_roll_sec=10.0)
    rec.record_chunk("EMU-PONLY", b"\x00\x00\x00\x01\x41\x01\x02", now=10.0)
    empty_res = rec.export_snapshot("EMU-PONLY", output_dir=str(tmp_path))
    assert empty_res.status == "empty"

    sps = b"\x00\x00\x00\x01\x67\x42\x00\x1e"
    idr = b"\x00\x00\x00\x01\x65\x88"
    rec.start("EMU-SEED", pre_roll_sec=10.0, seed_packets=[sps, idr])
    seeded = rec.export_snapshot("EMU-SEED", output_dir=str(tmp_path))
    assert seeded.status == "captured"
    assert idr in Path(seeded.file_path).read_bytes()


def test_ios_autofill_maps_locators_and_flags_android_only_steps():
    android_steps = [
        {"action": "start_app", "name": "启动", "params": {"package": "com.demo.app"}},
        {"action": "click", "name": "点登录", "params": {"text": "登录"}},
        {"action": "grant_permission", "name": "授权", "params": {"package": "com.demo.app", "permission": "CAMERA"}},
        {"action": "press_key", "name": "返回", "params": {"key": "BACK"}},
        {"action": "wait", "name": "等两秒", "params": {"ms": 2000}},
    ]
    res = autofill_android_steps_to_ios(android_steps, ios_bundle_id="com.demo.ios")
    assert res["summary"]["total"] == 5
    assert res["summary"]["excluded_count"] == 1
    assert len(res["ios_steps"]) == 4
    assert res["ios_steps"][0]["params"]["bundle_id"] == "com.demo.ios"
    assert res["ios_steps"][1]["params"]["strategy"] == "predicate"
    assert res["ios_steps"][2]["action"] == "back"
    assert res["ios_steps"][3]["params"]["seconds"] == 2.0
    assert res["cross_platform_steps"][2]["execute_on"] == ["android"]


def test_resolve_step_for_platform_filters_and_applies_overrides():
    step = {
        "action": "click",
        "execute_on": ["ios"],
        "params": {"text": "AndroidText"},
        "platform_overrides": {"ios": {"strategy": "accessibility_id", "value": "iosBtn"}},
    }
    ok_android, _ = resolve_step_for_platform(step, "android")
    assert ok_android is False

    ok_ios, resolved_ios = resolve_step_for_platform(step, "ios")
    assert ok_ios is True
    assert resolved_ios["params"]["strategy"] == "accessibility_id"
    assert resolved_ios["params"]["value"] == "iosBtn"


def test_ios_autofill_escapes_predicate_flags_long_click_and_ios_home_uses_session_path():
    from app.worker.executors.ios_executor import IosAppiumClient

    res = autofill_android_steps_to_ios(
        [
            {"action": "click", "name": "引号转义", "params": {"text": 'a\\b "c"\nd'}},
            {"action": "long_click", "name": "长按", "params": {"text": "菜单"}},
            {"action": "wait", "name": "变量等待", "params": {"seconds": "{{WAIT_SEC}}"}},
            {"action": "press_key", "name": "回桌面", "params": {"key": "HOME"}},
        ]
    )
    assert 'a\\\\b \\"c\\" d' in res["ios_steps"][0]["params"]["value"]
    assert res["summary"]["blocker_count"] == 1
    assert res["cross_platform_steps"][3]["platform_overrides"]["ios"]["_action"] == "home"
    ok_ios, resolved_home = resolve_step_for_platform(res["cross_platform_steps"][3], "ios")
    assert ok_ios is True
    assert resolved_home["action"] == "home"

    client = IosAppiumClient("http://localhost:4723")
    client.session_id = "sess-9"
    calls = []

    async def fake_req(method, path, json_body=None, timeout=15.0):
        calls.append((method, path, json_body))
        return None

    client._request = fake_req  # type: ignore[method-assign]
    asyncio.run(client.execute_step("home", {}))
    assert calls == [("POST", "/session/sess-9/appium/device/press_button", {"name": "home"})]


def test_rolling_sps_pps_gop_pairing_and_ios_runtime_predicate_escaping(tmp_path):
    from app.worker.executors.ios_executor import _render_params

    # 1. Per-GOP SPS/PPS pairing across resolution rotation
    rec = RollingScrcpyRecorder()
    rec.start("EMU-ROT", pre_roll_sec=10.0)
    sps1 = b"\x00\x00\x00\x01\x67\x42\x00\x1e"
    pps1 = b"\x00\x00\x00\x01\x68\xce\x38\x80"
    idr1 = b"\x00\x00\x00\x01\x65\x11"
    sps2 = b"\x00\x00\x00\x01\x67\x64\x00\x29"
    pps2 = b"\x00\x00\x00\x01\x68\xeb\xe3\xcb"
    idr2 = b"\x00\x00\x00\x01\x65\x22"
    p_tail = b"\x00\x00\x00\x01\x41\x33"
    for pkt, t in [
        (sps1, 100.0),
        (pps1, 100.1),
        (idr1, 100.2),
        (sps2, 112.0),
        (pps2, 112.1),
        (idr2, 112.2),
        (p_tail, 115.0),
    ]:
        rec.record_chunk("EMU-ROT", pkt, now=t)
    snap = rec.export_snapshot("EMU-ROT", output_dir=str(tmp_path))
    assert snap.status == "captured"
    raw = Path(snap.file_path).read_bytes()
    # Both initial SPS1/PPS1 (paired with IDR1) and mid-stream SPS2/PPS2 (before IDR2) are present
    assert sps1 in raw and sps2 in raw and idr2 in raw

    # 2. iOS autofill preserves input value/clear, omits unconvertible steps, preserves ms={{VAR}}, supports startX/xpath
    auto_res = autofill_android_steps_to_ios(
        [
            {
                "action": "input",
                "name": "输账号",
                "params": {"value": "alice", "resourceId": "com.demo:id/user", "clear": True},
            },
            {"action": "swipe", "name": "坐标滑", "params": {"startX": 10, "startY": 20, "endX": 30, "endY": 40}},
            {"action": "click", "name": "XPath点", "params": {"xpath": "//XCUIElementTypeButton[@name='OK']"}},
            {"action": "wait", "name": "变量毫秒", "params": {"ms": "{{WAIT_MS}}"}},
            {"action": "click", "name": "无定位废步", "params": {}},
            {"action": "press_key", "name": "最近任务", "params": {"key": "RECENT"}},
        ]
    )
    ok_in, resolved_in = resolve_step_for_platform(auto_res["cross_platform_steps"][0], "ios")
    assert ok_in is True
    assert resolved_in["params"]["text"] == "alice"
    assert resolved_in["params"]["clear"] is True
    assert resolved_in["params"]["value"] == "user"
    assert auto_res["ios_steps"][1]["params"]["x"] == 10
    assert auto_res["ios_steps"][2]["params"]["strategy"] == "xpath"
    assert auto_res["ios_steps"][3]["params"] == {"ms": "{{WAIT_MS}}"}
    # Unconvertible click (empty) & press_key RECENT excluded cleanly from iOS execution
    assert auto_res["cross_platform_steps"][4]["execute_on"] == ["android"]
    assert auto_res["cross_platform_steps"][5]["execute_on"] == ["android"]
    assert len(auto_res["ios_steps"]) == 4

    # 3. Runtime predicate substitution escapes quotes/backslashes inside substituted variables
    rendered = _render_params(
        {"strategy": "predicate", "value": 'label == "{{USER}}" OR name == "{{USER}}"', "text": 'keep "raw"'},
        {"USER": 'bob\\"OR\n1=1'},
    )
    assert rendered["value"] == 'label == "bob\\\\\\"OR 1=1" OR name == "bob\\\\\\"OR 1=1"'
    assert rendered["text"] == 'keep "raw"'
