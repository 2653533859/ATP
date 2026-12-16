import asyncio
import hashlib
import json
import re
from collections import deque
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.redis_client import (
    delete_json_cache,
    delete_json_cache_pattern,
    get_json_cache,
    set_json_cache,
)
from app.models.mock import MockRule, MockMethod

router = APIRouter(tags=["mock-server"])

_MAX_LOGS = 50
_MAX_RECORDED_SAMPLES = 20
_request_logs: dict[int, deque] = {}


def _get_logs(project_id: int) -> deque:
    if project_id not in _request_logs:
        _request_logs[project_id] = deque(maxlen=_MAX_LOGS)
    return _request_logs[project_id]


def get_mock_logs(project_id: int) -> list[dict]:
    return list(_get_logs(project_id))


def _normalize_path(path: str) -> str:
    return "/" + path.lstrip("/")


def _candidate_methods(method: str) -> list[MockMethod]:
    if method == "HEAD":
        return [MockMethod.GET, MockMethod.ANY]
    if method == "OPTIONS":
        return [MockMethod.ANY]
    return [MockMethod(method), MockMethod.ANY]


def _path_matches_template(template: str, actual: str) -> bool:
    pattern_parts: list[str] = []
    cursor = 0

    for match in re.finditer(r"\{[^/{}]+\}", template):
        pattern_parts.append(re.escape(template[cursor : match.start()]))
        pattern_parts.append(r"[^/]+")
        cursor = match.end()

    pattern_parts.append(re.escape(template[cursor:]))
    pattern = "^" + "".join(pattern_parts) + "$"
    return re.fullmatch(pattern, actual) is not None


def _build_rule_stmt(project_id: int, candidate_methods: list[MockMethod]):
    return (
        select(MockRule)
        .where(
            MockRule.project_id == project_id,
            MockRule.is_enabled.is_(True),
            MockRule.method.in_(candidate_methods),
        )
        .order_by(MockRule.method == MockMethod.ANY, MockRule.id.desc())
    )


def _rule_priority(rule: MockRule, candidate_methods: list[MockMethod]) -> tuple[int, int, int, int, int, int]:
    """Return a stable priority so broad rules cannot shadow specific ones."""
    path = str(getattr(rule, "path", "") or "")
    placeholders = re.findall(r"\{[^/{}]+\}", path)
    path_segments = [segment for segment in path.split("/") if segment]
    literal_parts = [re.sub(r"\{[^/{}]+\}", "", segment) for segment in path_segments]
    conditions = getattr(rule, "match_conditions", None) or {}
    condition_count = sum(
        len(values)
        for values in (conditions.get("query"), conditions.get("headers"), conditions.get("body"))
        if isinstance(values, dict)
    )
    method_is_exact = int(bool(candidate_methods) and getattr(rule, "method", None) == candidate_methods[0])
    return (
        method_is_exact,
        sum(bool(part) for part in literal_parts),
        -len(placeholders),
        sum(len(part) for part in literal_parts),
        condition_count,
        int(getattr(rule, "id", 0) or 0),
    )


def _ordered_rules(rules: list[MockRule], candidate_methods: list[MockMethod]) -> list[MockRule]:
    return sorted(rules, key=lambda rule: _rule_priority(rule, candidate_methods), reverse=True)


def _match_conditions(rule: MockRule, request_data: dict) -> bool:
    conditions = rule.match_conditions or {}
    for source_key, actual_data in (
        ("query", request_data.get("query", {})),
        ("headers", request_data.get("headers", {})),
        ("body", request_data.get("body", {})),
    ):
        expected = conditions.get(source_key) or {}
        for key, value in expected.items():
            lookup_key = key.lower() if source_key == "headers" else key
            if not _condition_matches_value(actual_data, lookup_key, value):
                return False
    return True


def _condition_matches_value(actual_data: dict, key: str, expected: object) -> bool:
    """Match a condition without evaluating user-provided code or expressions."""
    if isinstance(expected, dict):
        if len(expected) != 1:
            return False
        operator, operand = next(iter(expected.items()))
        exists = key in actual_data
        actual_value = actual_data.get(key)
        if operator == "$exists":
            return isinstance(operand, bool) and exists is operand
        if not exists:
            return False
        if operator == "$contains":
            return isinstance(operand, str) and operand in str(actual_value)
        if operator == "$in":
            return isinstance(operand, list) and any(str(actual_value) == str(candidate) for candidate in operand)
        return False

    actual_value = actual_data.get(key)
    return str(actual_value) == str(expected)


def _render_template_text(template: str | None, request_data: dict) -> str:
    if not template:
        return ""

    def replacer(match: re.Match[str]) -> str:
        source = match.group(1)
        key = match.group(2).lower() if source == "headers" else match.group(2)
        return str((request_data.get(source) or {}).get(key, ""))

    return re.sub(r"\{\{\s*(query|headers|body)\.([\w.-]+)\s*\}\}", replacer, template)


_CACHE_EXCLUDED_HEADERS = frozenset(
    {
        "authorization",
        "cookie",
        "proxy-authorization",
        "x-api-key",
        "host",
        "connection",
        "content-length",
        "user-agent",
        "accept",
        "accept-encoding",
        "accept-language",
        "date",
        "x-request-id",
        "x-trace-id",
        "x-forwarded-for",
        "x-forwarded-proto",
        "x-real-ip",
    }
)


def _cache_key(project_id: int, normalized: str, candidate_methods: list[MockMethod], request_data: dict) -> str:
    filtered_headers = {
        k: v for k, v in (request_data.get("headers") or {}).items() if str(k).lower() not in _CACHE_EXCLUDED_HEADERS
    }
    canonical_request = {
        "query": request_data.get("query") or {},
        "headers": filtered_headers,
        "body": request_data.get("body") or {},
    }
    path_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
    req_hash = hashlib.sha256(
        json.dumps(canonical_request, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()[:32]
    return f"atp:mock:{project_id}:{candidate_methods[0].value}:{path_hash}:{req_hash}"


def _rule_matches_request(
    rule: MockRule | None,
    normalized: str,
    candidate_methods: list[MockMethod],
    request_data: dict,
) -> bool:
    if rule is None or not rule.is_enabled or rule.method not in candidate_methods:
        return False
    path_matches = _path_matches_template(rule.path, normalized) if "{" in rule.path else rule.path == normalized
    return path_matches and _match_conditions(rule, request_data)


async def invalidate_mock_cache(project_id: int) -> None:
    await delete_json_cache_pattern(f"atp:mock:{project_id}:*")


async def _record_sample(rule_id: int, request_data: dict, response_payload: dict):
    async with AsyncSessionLocal() as db:
        rule = await db.get(MockRule, rule_id)
        if not rule or not rule.record_requests:
            return
        samples = list(rule.recorded_samples or [])
        samples.insert(
            0,
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "request": request_data,
                "response": response_payload,
            },
        )
        rule.recorded_samples = samples[:_MAX_RECORDED_SAMPLES]
        await db.commit()


async def _find_matching_rule(
    project_id: int, normalized: str, candidate_methods: list[MockMethod], request_data: dict
):
    cache_key = _cache_key(project_id, normalized, candidate_methods, request_data)
    cached = await get_json_cache(cache_key)
    if cached is not None and cached.get("rule_id"):
        async with AsyncSessionLocal() as db:
            cached_rule = await db.get(MockRule, cached.get("rule_id"))
            if _rule_matches_request(cached_rule, normalized, candidate_methods, request_data):
                return cached_rule
        await delete_json_cache(cache_key)

    async with AsyncSessionLocal() as db:
        exact_stmt = (
            select(MockRule)
            .where(
                MockRule.project_id == project_id,
                MockRule.is_enabled.is_(True),
                MockRule.path == normalized,
                MockRule.method.in_(candidate_methods),
            )
            .order_by(MockRule.method == MockMethod.ANY, MockRule.id.desc())
        )
        result = await db.execute(exact_stmt)
        for rule in _ordered_rules(result.scalars().all(), candidate_methods):
            if _match_conditions(rule, request_data):
                await set_json_cache(cache_key, {"rule_id": rule.id}, ttl_seconds=180)
                return rule

        tmpl_stmt = _build_rule_stmt(project_id, candidate_methods)
        result = await db.execute(tmpl_stmt)
        for rule in _ordered_rules(result.scalars().all(), candidate_methods):
            if (
                "{" in rule.path
                and _path_matches_template(rule.path, normalized)
                and _match_conditions(rule, request_data)
            ):
                await set_json_cache(cache_key, {"rule_id": rule.id}, ttl_seconds=180)
                return rule

    return None


@router.api_route(
    "/mock/{project_id}/{path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"],
    include_in_schema=False,
)
async def mock_endpoint(project_id: int, path: str, request: Request):
    method = request.method.upper()
    normalized = _normalize_path(path)
    body_data = {}
    try:
        body_bytes = await request.body()
        if body_bytes:
            body_data = json.loads(body_bytes.decode())
    except Exception:
        body_data = {}

    request_data = {
        "query": dict(request.query_params),
        "headers": {k.lower(): v for k, v in request.headers.items()},
        "body": body_data if isinstance(body_data, dict) else {},
    }

    rule = await _find_matching_rule(project_id, normalized, _candidate_methods(method), request_data)

    log_entry = {
        "method": method,
        "path": normalized,
        "matched": rule is not None,
        "rule_name": rule.name if rule else None,
        "status_code": rule.status_code if rule else 404,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    _get_logs(project_id).appendleft(log_entry)

    if rule is None:
        return JSONResponse(
            status_code=404,
            content={"detail": f"No mock rule matched: {method} {normalized}"},
        )

    if rule.delay_ms > 0:
        await asyncio.sleep(rule.delay_ms / 1000.0)

    headers = {k: str(v) for k, v in (rule.response_headers or {}).items()}
    content_type = headers.pop("Content-Type", headers.pop("content-type", None))
    body = (
        _render_template_text(rule.response_body, request_data) if rule.render_template else (rule.response_body or "")
    )

    response_payload = {
        "status_code": rule.status_code,
        "headers": headers,
        "body": body,
    }
    if rule.record_requests:
        await _record_sample(rule.id, request_data, response_payload)

    if content_type and "json" not in content_type:
        return PlainTextResponse(
            content=body,
            status_code=rule.status_code,
            headers=headers,
            media_type=content_type,
        )

    return Response(
        content=body,
        status_code=rule.status_code,
        headers=headers,
        media_type=content_type or "application/json",
    )
