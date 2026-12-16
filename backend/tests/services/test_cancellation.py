from unittest.mock import Mock

import pytest
import redis

from app.services import cancellation, mobile_special_control, performance_control, web_run_control


@pytest.mark.parametrize(
    ("control", "domain"),
    [(mobile_special_control, "mobile-special"), (performance_control, "performance"), (web_run_control, "web-run")],
)
def test_cancellation_key_and_client_ownership(monkeypatch, control, domain):
    owned = Mock()
    factory = Mock(return_value=owned)
    monkeypatch.setattr(cancellation, "create_control_client", factory)
    key = f"atp:{domain}:cancel:42"
    control.request_cancel(42)
    owned.set.assert_called_once_with(key, "1", ex=3600)
    owned.close.assert_called_once()

    shared = Mock()
    shared.get.return_value = "1"
    assert control.is_cancel_requested(42, client=shared)
    shared.get.assert_called_once_with(key)
    control.clear_cancel_request(42, client=shared)
    shared.delete.assert_called_once_with(key)
    shared.close.assert_not_called()
    factory.assert_called_once()


def test_redis_outage_only_propagates_to_cancel_caller(monkeypatch):
    client = Mock()
    monkeypatch.setattr(cancellation, "create_control_client", lambda: client)
    client.set.side_effect = client.get.side_effect = client.delete.side_effect = redis.RedisError
    with pytest.raises(redis.RedisError):
        performance_control.request_cancel(1)
    assert not performance_control.is_cancel_requested(1)
    performance_control.clear_cancel_request(1)
    assert client.close.call_count == 3


def test_create_control_client_reuses_shared_connection_pool():
    cancellation._CONTROL_POOLS.clear()
    c1 = cancellation.create_control_client()
    c2 = cancellation.create_control_client()
    assert c1 is not c2
    assert c1.connection_pool is c2.connection_pool
