from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


def test_unix_android_worker_script_has_lf_and_safe_queue_contract():
    script_path = ROOT / "scripts" / "unix-android-worker.sh"
    raw = script_path.read_bytes()
    assert b"\r\n" not in raw

    content = raw.decode("utf-8")
    assert content.startswith("#!/usr/bin/env bash\n")
    for action in ("up)", "down)", "restart)", "status)", "logs)", "doctor)"):
        assert action in content

    assert 'DEFAULT_QUEUE_LIST="android,mobile_special"' in content
    assert "--pool=solo --concurrency=1" in content
    assert "ANDROID_WORKER_ID" in content
    assert "ANDROID_MULTI_NODE_ENABLED" in content
    assert "POSTGRES_HOST" in content
    assert "REDIS_HOST" in content
    assert "MINIO_HOST" in content
    assert "command -v adb" in content
    assert "Library/Android/sdk/platform-tools" in content
