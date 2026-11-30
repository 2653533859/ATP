"""Tests for CompatPageSet visual diff engine, API CRUD/review, and Auto.js ZIP export."""

import asyncio
import io
import zipfile

from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1 import compat_page_sets
from app.models.base import Base
from app.models.bootstrap import load_all_models
from app.models.compat_page_set import CompatPageResult, CompatPageSet, CompatVisualRun
from app.models.project import Project
from app.models.user import User, UserRole
from app.services.autojs_exporter import build_autojs_zip_bytes, precheck_autojs_export
from app.services.compat_page_diff import compare_page_screenshots


def _png_bytes(color: tuple[int, int, int], size: tuple[int, int] = (40, 60)) -> bytes:
    img = Image.new("RGB", size, color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_pillow_visual_diff_detects_identical_and_changed_regions():
    base = _png_bytes((255, 255, 255))
    same = _png_bytes((255, 255, 255))
    changed = Image.new("RGB", (40, 60), color=(255, 255, 255))
    for y in range(20):
        for x in range(40):
            changed.putpixel((x, y), (0, 0, 0))
    buf = io.BytesIO()
    changed.save(buf, format="PNG")

    identical_res = compare_page_screenshots(base, same)
    assert identical_res["status"] == "PASS"
    assert identical_res["diff_ratio"] == 0.0

    drift_res = compare_page_screenshots(base, buf.getvalue())
    assert drift_res["status"] == "FAIL"
    assert drift_res["diff_ratio"] > 20.0
    assert len(drift_res["diff_overlay_png"]) > 100


def test_autojs_precheck_and_zip_bundle_contents():
    steps = [
        {"action": "start_app", "name": "启动", "params": {"package": "com.demo.app"}},
        {"action": "click", "name": "点登录", "params": {"text": "登录"}},
        {
            "action": "click_image",
            "name": "点图标",
            "params": {"image_object_name": "visual-templates/projects/1/tpl_1.png"},
        },
        {"action": "network_profile", "name": "断网", "params": {"profile": "offline"}},
    ]
    precheck = precheck_autojs_export(steps)
    assert precheck["ok"] is True
    assert len(precheck["issues"]) == 1
    assert precheck["issues"][0]["severity"] == "warning"

    zip_bytes, manifest = build_autojs_zip_bytes(
        case_id=10,
        case_code="AND-10",
        case_name="离线回归",
        steps=steps,
        assets={"visual-templates/projects/1/tpl_1.png": b"fake-png-data"},
    )
    assert manifest["step_count"] == 4
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert {"manifest.json", "runtime.js", "main.js", "assets/tpl_1.png"} <= names
        main_js = zf.read("main.js").decode("utf-8")
        assert "runtime.clickStep(" in main_js
        assert 'runtime.clickImageStep("assets/tpl_1.png")' in main_js


def test_compat_page_set_models_crud_and_review_workflow():
    load_all_models()

    async def _run() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        async with session_maker() as db:
            from app.models.device import Device, DeviceStatus

            admin = User(username="compat_admin", email="compat@example.com", hashed_password="x", role=UserRole.admin)
            db.add(admin)
            await db.flush()
            proj = Project(name="CompatProj", description="", owner_id=admin.id)
            d1 = Device(id=1, serial="DEV-1", status=DeviceStatus.online)
            d2 = Device(id=2, serial="DEV-2", status=DeviceStatus.online)
            db.add_all([proj, d1, d2])
            await db.commit()
            await db.refresh(proj)

            created = await compat_page_sets.create_compat_page_set(
                proj.id,
                compat_page_sets.CompatPageSetCreateIn(
                    name="核心页面兼容性集",
                    app_package="com.demo.app",
                    pages=[compat_page_sets.CompatPageDef(key="home", title="首页")],
                    device_ids=[1, 2],
                    baseline_device_id=1,
                ),
                db=db,
                user=admin,
            )
            assert created["id"] > 0

            listed = await compat_page_sets.list_compat_page_sets(proj.id, db=db, user=admin)
            assert len(listed) == 1

            run = CompatVisualRun(
                page_set_id=created["id"],
                project_id=proj.id,
                status="completed",
                baseline_device_id=1,
                device_ids_json=[1, 2],
                summary_json={"total": 1, "counts": {"WARNING": 1}},
            )
            db.add(run)
            await db.flush()
            res_row = CompatPageResult(
                run_id=run.id,
                device_id=2,
                device_serial="DEV-2",
                device_label="Pixel 8",
                page_key="home",
                page_title="首页",
                screenshot_object="compat-visual/runs/1/dev_2_home.png",
                diff_object="compat-visual/runs/1/diff_2_home.png",
                diff_ratio=4.5,
                status="WARNING",
            )
            db.add(res_row)
            await db.commit()
            await db.refresh(res_row)

            detail = await compat_page_sets.get_compat_visual_run_detail(run.id, db=db, user=admin)
            assert len(detail["results"]) == 1
            assert detail["results"][0]["diff_ratio"] == 4.5

            reviewed = await compat_page_sets.review_compat_visual_result(
                res_row.id,
                compat_page_sets.CompatRunReviewIn(reviewer_status="PASS", reviewer_note="圆角微差可接受"),
                db=db,
                user=admin,
            )
            assert reviewed["reviewer_status"] == "PASS"
            assert reviewed["reviewer_note"] == "圆角微差可接受"

        await engine.dispose()

    asyncio.run(_run())


def test_compat_key_validation_missing_baseline_and_storage_media_access(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from pydantic import ValidationError
    from types import SimpleNamespace
    from app.api.v1 import storage
    from app.models.device import Device, DeviceStatus

    with pytest.raises(ValidationError):
        compat_page_sets.CompatPageDef(key="../escape", title="Bad")

    # storage.py allows compat-visual/ for project viewer and denies unrelated user
    assert "compat-visual/" in storage._MEDIA_ALLOWED_PREFIXES
    load_all_models()

    async def _run_media_and_baseline() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        async with session_maker() as db:
            admin = User(username="c_adm", email="ca@example.com", hashed_password="x", role=UserRole.admin)
            viewer = User(username="c_view", email="cv@example.com", hashed_password="x", role=UserRole.viewer)
            db.add_all([admin, viewer])
            await db.flush()
            proj = Project(name="CompatAuthProj", description="", owner_id=admin.id)
            dev1 = Device(serial="BASE-DEV", status=DeviceStatus.online)
            dev2 = Device(serial="CAND-DEV", status=DeviceStatus.online)
            db.add_all([proj, dev1, dev2])
            await db.flush()

            page_set = CompatPageSet(
                project_id=proj.id,
                name="S1",
                pages_json=[{"key": "home", "title": "首页", "setup_steps": []}],
                device_ids_json=[dev1.id, dev2.id],
                baseline_device_id=dev1.id,
                created_by=admin.id,
            )
            db.add(page_set)
            await db.flush()
            run = CompatVisualRun(
                page_set_id=page_set.id,
                project_id=proj.id,
                status="pending",
                baseline_device_id=dev1.id,
                device_ids_json=[dev1.id, dev2.id],
                summary_json={},
                created_by=admin.id,
            )
            db.add(run)
            await db.commit()

            checked_projects = []

            async def fake_access(_db, _user, pid, role):
                checked_projects.append((pid, role))

            monkeypatch.setattr(storage, "assert_project_access", fake_access)
            await storage._ensure_media_access(db, viewer, f"compat-visual/runs/{run.id}/dev_{dev1.id}_home.png")
            assert checked_projects and checked_projects[0][0] == proj.id

            # Missing baseline screenshot must mark candidate ERROR (never PASS)
            monkeypatch.setattr(compat_page_sets.settings, "ATP_LOCAL_MODE", True)
            monkeypatch.setattr(compat_page_sets, "_use_android_worker", lambda: False, raising=False)

            async def fake_shot(device):
                return None if device.id == dev1.id else _png_bytes((200, 200, 200))

            monkeypatch.setattr(compat_page_sets, "_capture_compat_screenshot", fake_shot)
            monkeypatch.setattr(compat_page_sets, "upload_bytes", lambda *_a, **_kw: None)

            await compat_page_sets.execute_compat_visual_run(db, run.id)
            detail = await compat_page_sets.get_compat_visual_run_detail(run.id, db=db, user=admin)
            assert detail["status"] == "completed"
            statuses = {r["device_id"]: r["status"] for r in detail["results"]}
            assert statuses[dev1.id] == "ERROR"
            assert statuses[dev2.id] == "ERROR"

        await engine.dispose()

    asyncio.run(_run_media_and_baseline())


def test_autojs_exporter_neutralizes_js_and_shell_injections():
    steps = [
        {"action": "stop_app", "name": "恶意\nconsole.log('pwn')", "params": {"package": "com.demo;rm -rf /"}},
        {
            "action": "click_image",
            "name": "缺失图",
            "params": {"image_object_name": "visual-templates/projects/1/missing.png"},
        },
    ]
    precheck = precheck_autojs_export(steps, missing_assets={"visual-templates/projects/1/missing.png"})
    assert precheck["ok"] is False
    assert len(precheck["issues"]) == 2

    zip_bytes, _manifest = build_autojs_zip_bytes(
        case_id=1,
        case_code="AND');pwn();//",
        case_name="bad\nname",
        steps=steps,
        assets={},
        missing_assets={"visual-templates/projects/1/missing.png"},
    )
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        main_js = zf.read("main.js").decode("utf-8")
    assert "shell('am force-stop '" not in main_js
    assert "\nconsole.log('pwn')" not in main_js
    assert 'console.log("开始执行' in main_js


def test_cases_crud_autofill_ios_and_export_autojs_guards(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from types import SimpleNamespace
    from app.api.v1 import cases as cases_pkg
    from app.api.v1.cases import crud
    from app.models.case import CaseType
    from app.schemas.case import AutofillIosIn

    non_android_case = SimpleNamespace(
        id=5, module_id=2, case_type=CaseType.web, case_code="WEB-5", name="w", config={}
    )
    monkeypatch.setattr(
        cases_pkg, "_get_case_detail_or_404", lambda _db, _id: asyncio.sleep(0, result=non_android_case)
    )
    monkeypatch.setattr(
        cases_pkg,
        "_get_module_for_case_code",
        lambda _db, _mid: asyncio.sleep(0, result=SimpleNamespace(id=2, project_id=9)),
    )

    async def allow_access(*_a, **_kw):
        return None

    monkeypatch.setattr(crud, "assert_project_access", allow_access)
    user = SimpleNamespace(id=1, role=UserRole.engineer, username="e")

    with pytest.raises(HTTPException) as exc_ios:
        asyncio.run(crud.autofill_case_ios(5, AutofillIosIn(), db=SimpleNamespace(), current_user=user))
    assert exc_ios.value.status_code == 400

    with pytest.raises(HTTPException) as exc_zip:
        asyncio.run(crud.export_case_autojs_bundle(5, strict=True, db=SimpleNamespace(), current_user=user))
    assert exc_zip.value.status_code == 400


def test_compat_letterbox_diff_validation_isolation_and_autojs_inline_assets(monkeypatch):
    import pytest
    from fastapi import HTTPException
    from pydantic import ValidationError
    from types import SimpleNamespace
    from app.api.v1.cases import crud
    from app.models.case import CaseType
    from app.models.device import Device, DeviceStatus
    from app.schemas.case import AutofillIosIn

    # 1. Different aspect ratios with identical solid screen must PASS (no letterbox alpha FAIL)
    base_tall = _png_bytes((240, 240, 240), size=(108, 192))
    cand_taller = _png_bytes((240, 240, 240), size=(108, 240))
    ratio_res = compare_page_screenshots(base_tall, cand_taller)
    assert ratio_res["status"] == "PASS"
    assert ratio_res["diff_ratio"] == 0.0

    # 2. Schema guards duplicate page keys & invalid setup step action
    with pytest.raises(ValidationError):
        compat_page_sets.CompatPageDef(key="home", title="首页", setup_steps=[{"params": {}}])
    with pytest.raises(ValidationError):
        compat_page_sets.CompatPageSetCreateIn(
            name="dup",
            pages=[
                compat_page_sets.CompatPageDef(key="home", title="首页"),
                compat_page_sets.CompatPageDef(key="home", title="重复"),
            ],
            device_ids=[1],
        )

    # 3. Auto.js extracts inline data:image/ & template_base64 assets + press_key warnings + \u2028 escape
    inline_b64 = __import__("base64").b64encode(base_tall).decode("ascii")
    inline_steps = [
        {"action": "press_key", "name": "菜单键", "params": {"key": "MENU"}},
        {
            "action": "input",
            "name": "行分隔\u2028测试",
            "params": {"text": "hi\u2028\u2029there", "target_text": "用户名"},
        },
        {
            "action": "click_image",
            "name": "内联图",
            "params": {"image_object_name": f"data:image/png;base64,{inline_b64}"},
        },
        {"action": "click_image", "name": "Base64字段", "params": {"template_base64": inline_b64}},
        "invalid_non_dict_step",
    ]
    pre = precheck_autojs_export(inline_steps)  # type: ignore[arg-type]
    assert pre["ok"] is True
    assert any("MENU" in item["message"] for item in pre["issues"])
    zip_bytes, _ = build_autojs_zip_bytes(
        case_id=2,
        case_code="AND-2",
        case_name="inline",
        steps=inline_steps,  # type: ignore[arg-type]
    )
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = set(zf.namelist())
        assert "assets/inline_step_3.png" in names
        assert "assets/inline_step_4.png" in names
        main_js = zf.read("main.js").decode("utf-8")
        assert '"targetText": "用户名"' in main_js
        assert "\u2028" not in main_js and "\u2029" not in main_js and "\\u2028\\u2029" in main_js

    # 4. Multi-device compat run commits lease immediately, isolates HTTPException, and cleans MinIO on delete
    load_all_models()

    async def _run_isolation_and_delete() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        async with session_maker() as db:
            admin = User(username="iso_admin", email="iso@example.com", hashed_password="x", role=UserRole.admin)
            db.add(admin)
            await db.flush()
            proj = Project(name="IsoProj", description="", owner_id=admin.id)
            dev_ok1 = Device(serial="ISO-1", status=DeviceStatus.online)
            dev_boom = Device(serial="ISO-2", status=DeviceStatus.online)
            dev_ok3 = Device(serial="ISO-3", status=DeviceStatus.online)
            db.add_all([proj, dev_ok1, dev_boom, dev_ok3])
            await db.commit()

            # Non-member blocked BEFORE project existence 404 check
            with pytest.raises(HTTPException) as exc_perm:

                async def deny_perm(*_a, **_kw):
                    raise HTTPException(status_code=403, detail="forbidden")

                monkeypatch.setattr(compat_page_sets, "assert_project_access", deny_perm)
                await compat_page_sets.create_compat_page_set(
                    999999,
                    compat_page_sets.CompatPageSetCreateIn(
                        name="NoPerm",
                        pages=[compat_page_sets.CompatPageDef(key="home", title="首页")],
                        device_ids=[dev_ok1.id],
                    ),
                    db=db,
                    user=admin,
                )
            assert exc_perm.value.status_code == 403

            async def allow_perm(*_a, **_kw):
                return None

            monkeypatch.setattr(compat_page_sets, "assert_project_access", allow_perm)
            page_set = CompatPageSet(
                project_id=proj.id,
                name="IsoSet",
                pages_json=[
                    {"key": "home", "title": "首页", "setup_steps": [{"action": "wait", "params": {"ms": 10}}]}
                ],
                device_ids_json=[dev_ok1.id, dev_boom.id, dev_ok3.id],
                baseline_device_id=dev_ok1.id,
                created_by=admin.id,
            )
            db.add(page_set)
            await db.flush()
            run = CompatVisualRun(
                page_set_id=page_set.id,
                project_id=proj.id,
                status="pending",
                baseline_device_id=dev_ok1.id,
                device_ids_json=[dev_ok1.id, dev_boom.id, dev_ok3.id],
                summary_json={},
                created_by=admin.id,
            )
            db.add(run)
            await db.commit()

            monkeypatch.setattr(compat_page_sets.settings, "ATP_LOCAL_MODE", False)
            monkeypatch.setattr(compat_page_sets.settings, "ANDROID_MULTI_NODE_ENABLED", False)
            monkeypatch.setattr(compat_page_sets, "_use_android_worker", lambda: False, raising=False)
            monkeypatch.setattr(compat_page_sets, "upload_bytes", lambda *_a, **_kw: None)

            async def flaky_exec(device, _action, _params, **_kw):
                if device.id == dev_boom.id:
                    raise HTTPException(status_code=503, detail="worker down")
                return {"success": True}

            monkeypatch.setattr(compat_page_sets, "_exec_compat_step", flaky_exec)
            monkeypatch.setattr(
                compat_page_sets,
                "_capture_compat_screenshot",
                lambda _dev: asyncio.sleep(0, result=_png_bytes((220, 220, 220))),
            )

            await compat_page_sets.execute_compat_visual_run(db, run.id)
            detail = await compat_page_sets.get_compat_visual_run_detail(run.id, db=db, user=admin)
            assert detail["status"] == "completed"
            by_dev = {r["device_id"]: r["status"] for r in detail["results"]}
            assert by_dev[dev_ok1.id] == "PASS"
            assert by_dev[dev_boom.id] == "ERROR"
            assert by_dev[dev_ok3.id] == "PASS"

            deleted_objs = []
            monkeypatch.setattr(
                compat_page_sets,
                "list_objects",
                lambda prefix: [SimpleNamespace(object_name=f"{prefix}dev_1_home.png")],
            )
            monkeypatch.setattr(compat_page_sets, "delete_file", lambda obj: deleted_objs.append(obj))
            await compat_page_sets.delete_compat_page_set(page_set.id, db=db, user=admin)
            assert deleted_objs == [f"compat-visual/runs/{run.id}/dev_1_home.png"]

        await engine.dispose()

    asyncio.run(_run_isolation_and_delete())

    # 5. crud.autofill_case_ios guards bad config.timeout value
    android_case = SimpleNamespace(
        id=9,
        module_id=2,
        case_type=CaseType.android,
        case_code="AND-9",
        name="t",
        description=None,
        summary=None,
        priority="P1",
        case_level="smoke",
        automation_status="auto",
        tags=[],
        preconditions=[],
        postconditions=[],
        dataset_id=None,
        dataset_version=None,
        config={"steps": [{"action": "wait", "name": "等", "params": {"ms": 500}}], "timeout": "bad-int"},
    )
    from app.api.v1 import cases as cases_pkg

    captured_cfg = {}

    class _FakeDb:
        def add(self, obj):
            captured_cfg["config"] = obj.config

        async def commit(self):
            return None

        async def refresh(self, _obj):
            return None

    monkeypatch.setattr(
        cases_pkg,
        "_get_case_detail_or_404",
        lambda _db, cid: asyncio.sleep(0, result=android_case if cid == 9 else SimpleNamespace(id=101)),
    )
    monkeypatch.setattr(
        cases_pkg,
        "_get_module_for_case_code",
        lambda _db, _mid: asyncio.sleep(0, result=SimpleNamespace(id=2, project_id=1)),
    )
    monkeypatch.setattr(crud, "assert_project_access", lambda *_a, **_kw: asyncio.sleep(0))
    monkeypatch.setattr(cases_pkg, "_generate_case_code", lambda *_a: asyncio.sleep(0, result="IOS-1"))
    monkeypatch.setattr(cases_pkg, "_normalize_string_list", lambda v: list(v or []))
    monkeypatch.setattr(cases_pkg, "_normalize_steps", lambda *_a: [])
    monkeypatch.setattr(cases_pkg, "_replace_case_steps", lambda *_a: asyncio.sleep(0))
    monkeypatch.setattr(cases_pkg, "invalidate_stats_cache", lambda *_a: asyncio.sleep(0))
    monkeypatch.setattr(
        crud.TestCaseDetailOut,
        "model_validate",
        staticmethod(lambda *_a, **_kw: SimpleNamespace(model_dump=lambda mode="json": {"id": 101})),
    )
    asyncio.run(
        crud.autofill_case_ios(
            9,
            AutofillIosIn(create_ios_case=True),
            db=_FakeDb(),
            current_user=SimpleNamespace(id=1, role=UserRole.engineer),
        )
    )
    assert captured_cfg["config"]["timeout_seconds"] == 120
