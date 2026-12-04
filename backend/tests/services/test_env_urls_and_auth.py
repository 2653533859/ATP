"""Tests for environment base URLs, relative URL resolution, auto-auth caching, and Web storage-state APIs."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from app.core.encryption import encrypt
from app.models.bootstrap import load_all_models
from app.models.environment import Environment, EnvVariable
from app.services import env_auth, url_resolver, variable_loader
from app.services.url_resolver import normalize_base_url, resolve_relative_url
from atp_device_engine.web_runner import _resolve_web_goto_url

load_all_models()


def test_normalize_base_url_and_resolve_relative_url():
    assert normalize_base_url(None) is None
    assert normalize_base_url("   ") is None
    assert normalize_base_url("https://api.example.com/") == "https://api.example.com"
    assert normalize_base_url("http://localhost:8080/v1/") == "http://localhost:8080/v1"

    with pytest.raises(ValueError):
        normalize_base_url("ftp://example.com")
    with pytest.raises(ValueError):
        normalize_base_url("https://user:pass@example.com")

    assert resolve_relative_url("/api/v1/users", "https://api.example.com/") == "https://api.example.com/api/v1/users"
    assert (
        resolve_relative_url("https://other.example.com/x", "https://api.example.com") == "https://other.example.com/x"
    )
    assert resolve_relative_url("//cdn.example.com/a.js", "https://api.example.com") == "//cdn.example.com/a.js"
    assert resolve_relative_url("/login", None) == "/login"

    assert (
        _resolve_web_goto_url("/dashboard", {"web_base_url": "https://web.example.com/"})
        == "https://web.example.com/dashboard"
    )
    assert (
        _resolve_web_goto_url("/dashboard", {"base_url": "https://api.example.com"})
        == "https://api.example.com/dashboard"
    )


def test_load_environment_variables_injects_base_urls_without_overriding_explicit_vars():
    env = Environment(
        id=10,
        name="Staging",
        project_id=1,
        base_url="https://api-staging.example.com",
        web_base_url="https://web-staging.example.com",
    )
    rows = [
        EnvVariable(id=1, env_id=10, key="base_url", value="https://override.example.com", is_secret=False),
    ]

    class _FakeResult:
        def scalars(self):
            return self

        def all(self):
            return rows

    class _FakeDB:
        async def execute(self, _stmt):
            return _FakeResult()

        async def get(self, model, pk):
            if model is Environment and pk == 10:
                return env
            return None

    loaded = asyncio.run(variable_loader.load_environment_variables_map(_FakeDB(), 10))
    assert loaded["base_url"] == "https://override.example.com"
    assert loaded["BASE_URL"] == "https://api-staging.example.com"
    assert loaded["web_base_url"] == "https://web-staging.example.com"
    assert loaded["WEB_BASE_URL"] == "https://web-staging.example.com"


def test_resolve_environment_auth_context_caches_and_clears(monkeypatch):
    monkeypatch.setattr(url_resolver, "__name__", url_resolver.__name__)
    monkeypatch.setattr("app.services.env_auth.validate_public_http_url", lambda u: u)

    calls = {"count": 0}

    class _FakeResp:
        status_code = 200
        cookies = {"sid": "cookie-123"}
        text = '{"data":{"token":"tok-secret-999"}}'

        def json(self):
            return {"data": {"token": "tok-secret-999"}}

    class _FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def request(self, method, url, **_kwargs):
            calls["count"] += 1
            assert method == "POST"
            assert url == "https://api.example.com/api/v1/login"
            return _FakeResp()

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)

    env = Environment(
        id=21,
        name="QA",
        project_id=2,
        base_url="https://api.example.com",
        auth_config={
            "enabled": True,
            "mode": "http",
            "method": "POST",
            "url": "/api/v1/login",
            "body_type": "json",
            "body": {"username": "tester"},
            "extractions": [{"variable": "token", "type": "jsonpath", "expression": "$.data.token"}],
            "inject_header_name": "Authorization",
            "inject_header_template": "Bearer {{token}}",
            "persist_cookies": True,
            "cache_ttl_seconds": 1800,
        },
    )

    class _FakeDB:
        committed = 0

        async def commit(self):
            self.committed += 1

        async def refresh(self, _obj):
            return None

    db = _FakeDB()
    # First call performs live login and stores encrypted cache
    ctx1 = asyncio.run(env_auth.resolve_environment_auth_context(db, env, {"base_url": "https://api.example.com"}))
    assert calls["count"] == 1
    assert ctx1.from_cache is False
    assert ctx1.variables["token"] == "tok-secret-999"
    assert ctx1.headers["Authorization"] == "Bearer tok-secret-999"
    assert ctx1.cookies == {"sid": "cookie-123"}
    assert env.auth_cache_encrypted is not None
    assert "tok-secret-999" not in env.auth_cache_encrypted  # Fernet encrypted, never plaintext!

    status = env_auth.get_auth_cache_status(env)
    assert status["has_cache"] is True
    assert status["expired"] is False
    assert status["variable_keys"] == ["token"]
    assert status["cookie_names"] == ["sid"]
    assert status["header_names"] == ["Authorization"]

    # Second call hits valid encrypted cache without making an HTTP call
    ctx2 = asyncio.run(env_auth.resolve_environment_auth_context(db, env, {"base_url": "https://api.example.com"}))
    assert calls["count"] == 1
    assert ctx2.from_cache is True
    assert ctx2.headers["Authorization"] == "Bearer tok-secret-999"

    # Force refresh triggers another HTTP login
    ctx3 = asyncio.run(
        env_auth.resolve_environment_auth_context(db, env, {"base_url": "https://api.example.com"}, force_refresh=True)
    )
    assert calls["count"] == 2
    assert ctx3.from_cache is False

    # Clear cache wipes encrypted fields
    asyncio.run(env_auth.clear_environment_auth_cache(db, env))
    assert env.auth_cache_encrypted is None
    assert env_auth.get_auth_cache_status(env)["has_cache"] is False

    # Expired cache forces re-login
    env.auth_cache_encrypted = encrypt(
        json.dumps(
            {
                "variables": {"token": "old"},
                "headers": {"Authorization": "Bearer old"},
                "cookies": {},
                "expires_at": "2020-01-01T00:00:00+00:00",
            }
        )
    )
    ctx4 = asyncio.run(env_auth.resolve_environment_auth_context(db, env, {"base_url": "https://api.example.com"}))
    assert calls["count"] == 3
    assert ctx4.variables["token"] == "tok-secret-999"


def test_web_assets_storage_state_get_and_put(monkeypatch):
    from app.api.v1 import web_assets

    store: dict[str, bytes] = {}

    async def _allow(*_args, **_kwargs):
        return None

    def _upload(obj_name: str, data: bytes, _ctype: str = "application/json") -> str:
        store[obj_name] = data
        return obj_name

    def _read(obj_name: str) -> bytes:
        if obj_name not in store:
            raise FileNotFoundError(obj_name)
        return store[obj_name]

    monkeypatch.setattr(web_assets, "_ensure_project", _allow)
    monkeypatch.setattr(web_assets, "upload_bytes", _upload)
    monkeypatch.setattr(web_assets, "read_bytes", _read)

    saved = asyncio.run(
        web_assets.save_web_storage_state_content(
            3,
            "admin_session",
            web_assets.WebStorageStateSaveIn(
                storage_state={"cookies": [{"name": "sid", "value": "abc"}], "origins": []}
            ),
            db=SimpleNamespace(),  # type: ignore[arg-type]
            user=SimpleNamespace(id=1),  # type: ignore[arg-type]
        )
    )
    assert saved.name == "admin_session"
    assert saved.object_name == "storage-states/projects/3/admin_session.json"

    loaded = asyncio.run(
        web_assets.get_web_storage_state_content(
            3,
            "admin_session",
            db=SimpleNamespace(),  # type: ignore[arg-type]
            user=SimpleNamespace(id=1),  # type: ignore[arg-type]
        )
    )
    assert loaded["name"] == "admin_session"
    assert loaded["storage_state"]["cookies"][0]["name"] == "sid"

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            web_assets.get_web_storage_state_content(
                3,
                "missing_session",
                db=SimpleNamespace(),  # type: ignore[arg-type]
                user=SimpleNamespace(id=1),  # type: ignore[arg-type]
            )
        )
    assert exc.value.status_code == 404


def test_mask_and_merge_auth_config_and_executor_redaction():
    from app.services.dataset_execution import redact_execution_evidence

    raw_cfg = {
        "enabled": True,
        "mode": "http",
        "url": "/login",
        "headers": {"X-Api-Key": "secret-api-key", "Content-Type": "application/json"},
        "body": {"username": "alice", "password": "plain-password", "nested": {"client_secret": "{{env_secret}}"}},
    }
    masked = env_auth.mask_auth_config(raw_cfg)
    assert masked is not None
    assert masked["headers"]["X-Api-Key"] == env_auth.MASK_SENTINEL
    assert masked["headers"]["Content-Type"] == "application/json"
    assert masked["body"]["username"] == "alice"
    assert masked["body"]["password"] == env_auth.MASK_SENTINEL
    assert masked["body"]["nested"]["client_secret"] == "{{env_secret}}"  # 模板引用不做掩码

    merged = env_auth.merge_masked_auth_config(
        {
            "enabled": True,
            "mode": "http",
            "url": "/login",
            "headers": {"X-Api-Key": env_auth.MASK_SENTINEL},
            "body": {"username": "bob", "password": env_auth.MASK_SENTINEL},
        },
        raw_cfg,
    )
    assert merged is not None
    assert merged["headers"]["X-Api-Key"] == "secret-api-key"
    assert merged["body"]["password"] == "plain-password"
    assert merged["body"]["username"] == "bob"

    redacted = redact_execution_evidence(
        {
            "headers": {"Authorization": "Bearer secret-tok", "Accept": "application/json"},
            "cookies": {"sid": "cookie-secret", "lang": "zh-CN"},
        },
        ["Authorization", "sid"],
    )
    assert redacted["headers"]["Authorization"] == "***"
    assert redacted["headers"]["Accept"] == "application/json"
    assert redacted["cookies"]["sid"] == "***"
    assert redacted["cookies"]["lang"] == "zh-CN"
