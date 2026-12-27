"""编排器对已派发 Worker 子运行的超时处理。"""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.case import RunStatus, TestRun
from app.services import web_run_control

logger = logging.getLogger(__name__)


async def timeout_worker_child(db: AsyncSession, child: TestRun, reason: str) -> bool:
    """先阻止新动作和迟到提交，再通知正在等待或执行的消费者。已完成的运行不改写。"""
    identity = child.identity_token
    await db.refresh(child, with_for_update=True)
    if child.identity_token != identity or child.status not in {RunStatus.pending, RunStatus.running}:
        await db.commit()
        return False

    child.status = RunStatus.error
    child.error_message = reason
    child.result_summary = {**(child.result_summary or {}), "stop_signal": "pending"}
    await db.commit()

    try:
        await asyncio.to_thread(web_run_control.request_cancel, child.id)
    except Exception:
        logger.warning("Worker 子运行 %s 超时，停止信号未送达", child.id, exc_info=True)
        signal, detail = "undelivered", "停止信号未送达"
    else:
        signal, detail = "requested", "已请求停止"

    # 发送通知期间不持有行锁，回写前重新核对归属和待通知状态。
    await db.refresh(child, with_for_update=True)
    if (
        child.identity_token != identity
        or child.status != RunStatus.error
        or (child.result_summary or {}).get("stop_signal") != "pending"
    ):
        await db.commit()
        return False
    child.error_message = f"{reason}，{detail}，请确认执行端已停止后再重试"
    child.result_summary = {**(child.result_summary or {}), "stop_signal": signal}
    await db.commit()
    try:
        from app.core.redis_client import publish_run_event

        await publish_run_event(
            child.id,
            {
                "type": "completed",
                "run_id": child.id,
                "status": RunStatus.error.value,
                "error_message": child.error_message,
            },
        )
    except Exception:
        logger.warning("发布子运行 %s 超时事件失败", child.id, exc_info=True)
    return True
