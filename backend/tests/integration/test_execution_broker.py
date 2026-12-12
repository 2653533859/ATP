"""验证 Celery 实际使用的传输层能建立通道，无需投递业务消息。"""

import pytest
from kombu import Connection

from app.core.config import settings


@pytest.mark.integration
def test_execution_broker_transport_opens_channel():
    # 只测试 Redis PING 无法发现 Kombu 与 redis-py 的版本不兼容。
    with Connection(settings.CELERY_BROKER_URL, connect_timeout=3) as connection:
        connection.ensure_connection(max_retries=0)
        channel = connection.channel()
        channel.close()
