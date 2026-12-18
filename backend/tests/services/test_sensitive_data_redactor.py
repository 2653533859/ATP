"""Unit tests for T4.1 Sensitive Test Data and Credentials Dynamic Redaction Gateway.

Tests:
1. mask_pii_text masks 11-digit mobile phones, 18-digit ID cards, 16-19 digit bank cards, and emails
2. Custom sensitive keywords / enterprise blacklist terms replaced with [REDACTED]
3. redact_pii_data recursively redacts nested dictionaries, lists, and masks sensitive key values
4. apply_pii_redaction_gateway deep-copies without mutating original objects
5. API test for POST /api/v1/security/mask-pii
"""

from __future__ import annotations


from app.models.bootstrap import load_all_models
from app.services.sensitive_data_redactor import (
    apply_pii_redaction_gateway,
    mask_pii_text,
    redact_pii_data,
)

load_all_models()


def test_mask_phone_numbers():
    text = "联系用户：张三，手机号是 13812345678，备用号码 19987654321。"
    masked = mask_pii_text(text)
    assert "13812345678" not in masked
    assert "19987654321" not in masked
    assert "138****5678" in masked
    assert "199****4321" in masked


def test_mask_resident_id_cards():
    text = "身份核验通过，身份证号：110101199003071234，请予以放行。"
    masked = mask_pii_text(text)
    assert "110101199003071234" not in masked
    assert "110101********1234" in masked


def test_mask_bank_cards():
    text = "扣款账户：6222021234567890123 (19位)，信用卡：4392123456789012 (16位)。"
    masked = mask_pii_text(text)
    assert "6222021234567890123" not in masked
    assert "4392123456789012" not in masked
    assert "6222********0123" in masked
    assert "4392********9012" in masked


def test_mask_email_addresses():
    text = "通知已发送至 alice@company.com 和 support@service.org。"
    masked = mask_pii_text(text)
    assert "alice@company.com" not in masked
    assert "al***@company.com" in masked
    assert "su***@service.org" in masked


def test_mask_custom_keywords():
    text = "项目包含 TOP_SECRET_KEY 以及核心商业机密代码。"
    masked = mask_pii_text(text, custom_keywords=["TOP_SECRET_KEY", "商业机密"])
    assert "TOP_SECRET_KEY" not in masked
    assert "商业机密" not in masked
    assert "[REDACTED]" in masked


def test_redact_pii_data_nested_dict():
    raw_response = {
        "user": {
            "name": "李四",
            "phone": "13900001111",
            "id_card": "31010119850512345X",
            "email": "lisi@example.com",
            "password": "CleartextPassword123!",
            "api_token": "secret_bearer_token_xyz",
        },
        "orders": [
            {"order_id": 1001, "card_no": "6225881234567890"},
        ],
        "status_code": 200,
        "is_active": True,
    }

    redacted = redact_pii_data(raw_response, custom_keywords=["李四"])

    # 1. Credential keys completely masked
    assert redacted["user"]["password"] == "******"
    assert redacted["user"]["api_token"] == "******"

    # 2. PII fields masked with pattern preservation
    assert redacted["user"]["phone"] == "139****1111"
    assert redacted["user"]["id_card"] == "310101********345X"
    assert redacted["user"]["email"] == "li***@example.com"
    assert redacted["user"]["name"] == "[REDACTED]"

    assert redacted["orders"][0]["card_no"] == "6225********7890"
    # Primitive numbers and bools preserved
    assert redacted["status_code"] == 200
    assert redacted["is_active"] is True


def test_apply_pii_redaction_gateway_does_not_mutate_original():
    original = {
        "password": "mypassword",
        "phone": "13800008888",
    }
    redacted = apply_pii_redaction_gateway(original)
    assert redacted["password"] == "******"
    assert redacted["phone"] == "138****8888"

    # Original untouched
    assert original["password"] == "mypassword"
    assert original["phone"] == "13800008888"


def test_redact_sensitive_data_covers_all_s01_categories_and_preserves_diagnostics():
    from app.services.sensitive_data_redactor import redact_sensitive_data, redact_sensitive_text

    markers = {
        "auth": "SYNTH_AUTH_01",
        "proxy_auth": "SYNTH_PROXY_02",
        "cookie": "SYNTH_COOKIE_03",
        "set_cookie": "SYNTH_SETCOOKIE_04",
        "x_api_key": "SYNTH_XAPIKEY_05",
        "x_auth_token": "SYNTH_XAUTHTOK_06",
        "password": "SYNTH_PASSWORD_07",
        "passwd": "SYNTH_PASSWD_08",
        "pwd": "SYNTH_PWD_09",
        "secret": "SYNTH_SECRET_10",
        "token": "SYNTH_TOKEN_11",
        "access_token": "SYNTH_ACCESSTOK_12",
        "refresh_token": "SYNTH_REFRESHTOK_13",
        "id_token": "SYNTH_IDTOK_14",
        "api_key": "SYNTH_APIKEY_15",
        "apikey": "SYNTH_APIKEY_16",
        "credential": "SYNTH_CREDENTIAL_17",
        "private_key": "SYNTH_PRIVKEY_18",
        "session_id": "SYNTH_SESSID_19",
        "bearer": "SYNTH_BEARER_20",
        "basic": "SYNTH_BASIC_21",
        "jwt": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJTWU5USF9KV1RfMjIifQ.SYNTH_SIG_22",
        "json_body": "SYNTH_JSONBODY_23",
        "qs_tok": "SYNTH_QSTOK_24",
    }

    payload = {
        "url": f"https://example.com/login?token={markers['qs_tok']}&page=1",
        "method": "POST",
        "locator": "//input[@type='password']",
        "headers": {
            "Authorization": f"Bearer {markers['auth']}",
            "Proxy-Authorization": f"Basic {markers['proxy_auth']}",
            "Cookie": f"sid={markers['cookie']}",
            "X-Api-Key": markers["x_api_key"],
            "X-Auth-Token": markers["x_auth_token"],
            "Content-Type": "application/json",
        },
        "header_list": [
            {"name": "Set-Cookie", "value": f"sid={markers['set_cookie']}; Path=/"},
            ["x-auth-token", markers["x_auth_token"]],
        ],
        "body": {
            "password": markers["password"],
            "PASSWD": markers["passwd"],
            "pwd": markers["pwd"],
            "clientSecret": markers["secret"],
            "token": markers["token"],
            "accessToken": markers["access_token"],
            "refresh_token": markers["refresh_token"],
            "id_token": markers["id_token"],
            "api_key": markers["api_key"],
            "apikey": markers["apikey"],
            "credential": markers["credential"],
            "private_key": markers["private_key"],
            "session_id": markers["session_id"],
            "nested_json": (f'{{"access_token": "{markers["json_body"]}", "assertions": [{{"passed": true}}]}}'),
        },
        "status_code": 200,
        "duration_ms": 145,
        "assertions": [{"expression": "$.status_code", "expected": 200, "actual": 200, "passed": True}],
        "log": (
            f"Basic authentication failed? No, Basic {markers['basic']} and Bearer {markers['bearer']} "
            f"and {markers['jwt']}"
        ),
    }

    redacted = redact_sensitive_data(payload)
    serialized = str(redacted)
    for marker in markers.values():
        assert marker not in serialized, f"Leaked marker: {marker}"

    # Normal diagnostic fields preserved
    assert redacted["status_code"] == 200
    assert redacted["duration_ms"] == 145
    assert redacted["method"] == "POST"
    assert redacted["locator"] == "//input[@type='password']"
    assert redacted["headers"]["Content-Type"] == "application/json"
    assert redacted["assertions"][0]["passed"] is True
    assert "Basic authentication failed?" in redacted["log"]
    assert "https://example.com/login?" in redacted["url"]
    assert "page=1" in redacted["url"]

    # Non-mutating
    assert payload["body"]["password"] == markers["password"]

    # Free text redaction
    err_text = redact_sensitive_text(
        f"HTTP 401 Proxy-Authorization: Basic {markers['proxy_auth']} Set-Cookie: s={markers['set_cookie']}; HttpOnly"
    )
    assert err_text is not None
    assert markers["proxy_auth"] not in err_text
    assert markers["set_cookie"] not in err_text
    assert "HTTP 401" in err_text


def test_redactor_handles_extended_urls_suffix_keys_allowlist_quotes_and_basic_phrases():
    from app.services.sensitive_data_redactor import (
        redact_sensitive_data,
        redact_sensitive_text,
        redact_url_credentials,
    )

    # 1. Extended URL schemes with userinfo
    for dsn, secret in [
        ("postgresql+asyncpg://dbuser:pg_pass123@db.internal:5432/atp", "pg_pass123"),
        ("redis://:redis_secret@cache.internal:6379/0", "redis_secret"),
        ("amqp://mq:rabbit_pw@broker.internal:5672/", "rabbit_pw"),
        ("wss://wsuser:ws_pass@stream.internal/ws", "ws_pass"),
    ]:
        redacted_dsn = redact_sensitive_text(dsn)
        assert redacted_dsn is not None
        assert secret not in redacted_dsn
        assert "[REDACTED]@" in redacted_dsn

    # 2. Suffix *_token / *_secret / *_password / *_key + explicit allowlist
    structured = redact_sensitive_data(
        {
            "client_secret": "sec_val",
            "webhook_secret": "wh_val",
            "bot_token": "bot_val",
            "db_password": "db_pw",
            "signing_key": "sig_val",
            "key": "Content-Type",
            "token_type": "Bearer",
            "max_tokens": 2048,
            "prompt_tokens": 120,
            "completion_tokens": 80,
            "total_tokens": 200,
            "secret_version": "v3",
            "is_key_step": True,
            "sort_key": "created_at",
            "cache_key": "run:42",
            "primary_key": "id",
            "foreign_key": "case_id",
            "key_step": 1,
            "row_key": "row-1",
            "active_key": "steps",
        }
    )
    assert structured["client_secret"] == "******"
    assert structured["webhook_secret"] == "******"
    assert structured["bot_token"] == "******"
    assert structured["db_password"] == "******"
    assert structured["signing_key"] == "******"
    assert structured["key"] == "Content-Type"
    assert structured["token_type"] == "Bearer"
    assert structured["max_tokens"] == 2048
    assert structured["prompt_tokens"] == 120
    assert structured["completion_tokens"] == 80
    assert structured["total_tokens"] == 200
    assert structured["secret_version"] == "v3"
    assert structured["is_key_step"] is True
    assert structured["sort_key"] == "created_at"
    assert structured["cache_key"] == "run:42"
    assert structured["primary_key"] == "id"
    assert structured["foreign_key"] == "case_id"
    assert structured["key_step"] == 1
    assert structured["row_key"] == "row-1"
    assert structured["active_key"] == "steps"

    inline = redact_sensitive_text(
        "client_secret=sec_inline webhook_secret=wh_inline X-Gitlab-Token: glpat-xyz999 bot_token=bot_inline "
        "token_type=Bearer cache_key=run_1 sort_key=asc"
    )
    assert inline is not None
    for secret in ("sec_inline", "wh_inline", "glpat-xyz999", "bot_inline"):
        assert secret not in inline
    assert "token_type=Bearer" in inline
    assert "cache_key=run_1" in inline
    assert "sort_key=asc" in inline

    # 3. Mixed quotes and escaped quotes in JSON/repr strings
    mixed = redact_sensitive_text("""{'cookie': 'a=1; b="2"', "token": "val\\"quoted\\""}""")
    assert mixed is not None
    assert "a=1" not in mixed
    assert "quoted" not in mixed
    assert "'cookie': '******'" in mixed
    assert '"token": "******"' in mixed

    # 4. Basic auth vs English prose
    basic_text = redact_sensitive_text(
        "Basic HTTP check and Basic JSON ok; leaked Basic dXNlcjpwYXNz and lowercase Basic ajpq"
    )
    assert basic_text is not None
    assert "Basic HTTP check" in basic_text
    assert "Basic JSON" in basic_text
    assert "dXNlcjpwYXNz" not in basic_text
    assert "ajpq" not in basic_text

    # 5. redact_url_credentials preserves phone-like MinIO path segments and presigned query params
    media_url = (
        "https://u:pw123@minio.local/atp/screenshots/runs/13812345678/step_0.png"
        "?X-Amz-Credential=minio/2026&X-Amz-Signature=deadbeef&secret=url_sec&access_token=url_tok&page=1"
    )
    safe_media_url = redact_url_credentials(media_url)
    assert "pw123" not in safe_media_url
    assert "url_sec" not in safe_media_url
    assert "url_tok" not in safe_media_url
    assert "/13812345678/" in safe_media_url
    assert "X-Amz-Credential=minio/2026" in safe_media_url
    assert "X-Amz-Signature=deadbeef" in safe_media_url
    assert "page=1" in safe_media_url


def test_redact_url_credentials_catches_extended_params_and_preserves_presigned_and_allowlist():
    from app.services.sensitive_data_redactor import redact_url_credentials

    url = (
        "https://cdn.example.com/file.png"
        "?token=tok_1&id_token=idt_2&session_id=sid_3&client_secret=cs_4&pwd=pw_5&x-auth-token=xat_6"
        "&X-Amz-Signature=sig_ok&X-Amz-Credential=cred_ok&X-Amz-Algorithm=AWS4-HMAC-SHA256"
        "&X-Amz-Date=20261218T000000Z&X-Amz-Expires=3600&X-Amz-SignedHeaders=host"
        "&token_type=Bearer&sort_key=created_at"
    )
    redacted = redact_url_credentials(url)
    for leaked in ("tok_1", "idt_2", "sid_3", "cs_4", "pw_5", "xat_6"):
        assert leaked not in redacted
    for preserved in (
        "X-Amz-Signature=sig_ok",
        "X-Amz-Credential=cred_ok",
        "X-Amz-Algorithm=AWS4-HMAC-SHA256",
        "X-Amz-Date=20261218T000000Z",
        "X-Amz-Expires=3600",
        "X-Amz-SignedHeaders=host",
        "token_type=Bearer",
        "sort_key=created_at",
    ):
        assert preserved in redacted


def test_apply_pii_redaction_gateway_extra_sensitive_keys_redacts_dict_values_only():
    payload = {
        "employee_salary": "88000",
        "note": "field employee_salary is confidential",
        "nested": '{"employee_salary": "99000", "name": "ok"}',
    }
    redacted = apply_pii_redaction_gateway(payload, extra_sensitive_keys=["employee_salary"])
    assert redacted["employee_salary"] == "******"
    assert redacted["note"] == "field employee_salary is confidential"
    assert '"employee_salary": "******"' in redacted["nested"]
    assert payload["employee_salary"] == "88000"


def test_inline_unquoted_kv_bracket_terminator_and_bearer_lookbehind_window():
    from app.services.sensitive_data_redactor import redact_sensitive_text

    bracketed = redact_sensitive_text("[token=abc123]next")
    assert bracketed == "[token=[REDACTED]]next"

    assert redact_sensitive_text("Authorization: Bearer secret-token") == "Authorization=[REDACTED]"
    assert redact_sensitive_text("https://example.com/cb?token=secret") == "https://example.com/cb?token=[REDACTED]"
    assert redact_sensitive_text("https://example.com/cb?token=[REDACTED]") == "https://example.com/cb?token=[REDACTED]"

    far_bearer = redact_sensitive_text(f"token_type={'x' * 40} Bearer secret_bearer_999")
    assert far_bearer is not None
    assert "secret_bearer_999" not in far_bearer
    assert "Bearer [REDACTED]" in far_bearer
