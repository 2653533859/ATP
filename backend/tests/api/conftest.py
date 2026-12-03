"""共享的 fake 依赖与模块替身，避免每个 api 测试文件单独注入造成冲突。"""

import sys
import types


def fake_require_admin():
    return None


def fake_require_engineer():
    return None


_minio_stub = types.SimpleNamespace(
    list_objects=lambda prefix: [],
    delete_file=lambda object_name: None,
    ensure_bucket=lambda: None,
    read_bytes=lambda *_a, **_kw: b"",
    upload_bytes=lambda *_a, **_kw: None,
    download_file=lambda *_a, **_kw: None,
    upload_file=lambda *_a, **_kw: None,
    presigned_url=lambda *_a, **_kw: "",
    get_client=lambda *_a, **_kw: None,
)

# 单一字段清单：stub 定义与「已存在时补缺字段」循环共用，避免二者脱节
_MINIO_STUB_FIELDS = (
    "list_objects",
    "delete_file",
    "ensure_bucket",
    "read_bytes",
    "upload_bytes",
    "download_file",
    "upload_file",
    "presigned_url",
    "get_client",
)

if "app.core.minio_client" not in sys.modules:
    sys.modules["app.core.minio_client"] = _minio_stub
else:
    # 已 stub 但可能缺字段时，补齐共用字段
    _existing = sys.modules["app.core.minio_client"]
    for _name in _MINIO_STUB_FIELDS:
        if not hasattr(_existing, _name):
            setattr(_existing, _name, getattr(_minio_stub, _name))

# 本地无 redis / celery 时的兜底 stub，setdefault 不影响 CI 真依赖
sys.modules.setdefault(
    "app.core.redis_client",
    types.SimpleNamespace(
        get_json_cache=lambda *a, **kw: None,
        get_json_cache_many=lambda *a, **kw: [],
        set_json_cache=lambda *a, **kw: None,
        set_json_cache_many=lambda *a, **kw: None,
        delete_json_cache=lambda *a, **kw: None,
        delete_json_cache_pattern=lambda *a, **kw: None,
        publish_run_event=lambda *a, **kw: None,
        get_async_redis=lambda *a, **kw: None,
    ),
)


def override_api_dependencies(app, *, db_override, user_override):
    """按依赖参数名覆盖 db/current_user，避免跨测试文件时模块身份漂移导致 override 失配。"""

    def dependant_roots(routes):
        roots = []
        for route in routes:
            original = getattr(route, "original_router", None)
            if original is not None:
                roots.extend(dependant_roots(getattr(original, "routes", [])))
                continue
            dependant = getattr(route, "dependant", None)
            if dependant is not None:
                roots.append(dependant)
        return roots

    stack = dependant_roots(app.routes)
    while stack:
        dependant = stack.pop()
        stack.extend(dependant.dependencies)
        call = getattr(dependant, "call", None)
        if call is None:
            continue
        name = getattr(dependant, "name", "") or ""
        call_name = getattr(call, "__name__", "")
        if name == "db" or call_name == "get_db":
            app.dependency_overrides[call] = db_override
        elif name == "current_user":
            app.dependency_overrides[call] = user_override
