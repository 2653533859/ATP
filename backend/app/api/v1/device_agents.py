"""远程设备接入点（Device Agent）API 与 Agent WebSocket 端点。

- ``WS /ws/device-agent``：B 机 Agent 的反向隧道长连接
- ``GET /device-agents/``：接入点列表（前端设备中心展示）
- ``DELETE /device-agents/{agent_id}``：删除离线接入点并释放隧道端口映射
- ``POST /device-agents/{agent_id}/link-probe``：主动测量 B→A 吞吐
- ``GET /device-agents/agent-script``：下载 Agent 脚本
"""

import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocket

from app.api.deps import get_current_user, require_engineer
from app.core.config import settings
from app.core.package_paths import bundled_resource
from app.core.database import AsyncSessionLocal, sync_engine as engine
from app.core.security import decode_token
from app.device_agents.tunnel_hub import tunnel_hub, tunnel_worker_id
from app.device_agents.protocol import tunnel_serial
from app.models.device import Device
from app.models.device_agent import RemoteAgent, RemoteAgentDevice
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)

router = APIRouter()
ws_router = APIRouter()

AGENT_SCRIPT_PATH = bundled_resource("scripts/device_agent.py")


def _authenticate_ws_token(websocket: WebSocket) -> Optional[str]:
    """校验 WS 握手头或 Query 参数中的认证 Token。"""
    auth_header = websocket.headers.get("authorization") or ""
    token = ""
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    elif "token" in websocket.query_params:
        token = websocket.query_params["token"].strip()

    if not token:
        if settings.ATP_LOCAL_MODE:
            return "local_admin"
        return None

    if token == settings.APP_SECRET_KEY:
        return "admin"

    try:
        payload = decode_token(token)
        sub = payload.get("sub")
        if sub and payload.get("type") == "access":
            return str(sub)
    except Exception:
        pass

    return None


@ws_router.websocket("/ws/device-agent")
async def device_agent_ws(websocket: WebSocket):
    """Agent 反向隧道长连接（默认已由 ATP-Desktop 纯 HTTPS 客户端替代并下线）。"""
    if not settings.LEGACY_DEVICE_AGENT_ENABLED:
        await websocket.accept()
        try:
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "error",
                        "code": "deprecated_tunnel",
                        "message": "旧版 WS /ws/device-agent 反向隧道已下线，请下载运行 ATP-Desktop 客户端",
                    },
                    ensure_ascii=False,
                )
            )
        except Exception:
            pass
        await websocket.close(code=4410)
        return

    username = _authenticate_ws_token(websocket)
    if username is not None:
        if settings.ATP_LOCAL_MODE and username == "local_admin":
            username = settings.FIRST_ADMIN_USERNAME
        async with AsyncSessionLocal() as db:
            user = await db.scalar(select(User).where(User.username == username))
            if user is None or not user.is_active or user.role not in {UserRole.admin, UserRole.engineer}:
                username = None
    await websocket.accept()
    if username is None:
        try:
            await websocket.send_text(
                json.dumps(
                    {
                        "type": "error",
                        "message": (
                            "鉴权失败：请在启动 Agent 时提供有效的认证 Token"
                            "（Authorization: Bearer <token> 或 --token <token>）"
                        ),
                    },
                    ensure_ascii=False,
                )
            )
        except Exception:
            pass
        await websocket.close(code=4401)
        return
    await tunnel_hub.handle_session(websocket, token_user=username)


@router.get("/")
def list_device_agents(current_user: User = Depends(get_current_user)):
    """接入点列表；未启用旧反向隧道时返回空列表与退役提示。"""
    del current_user
    if not settings.LEGACY_DEVICE_AGENT_ENABLED:
        return {"items": [], "deprecated": True}
    return {"items": tunnel_hub.list_agents()}


@router.post("/{agent_id}/link-probe")
async def probe_device_agent_link(agent_id: int, current_user: User = Depends(get_current_user)):
    """主动测量该接入点 B→A 上行吞吐。"""
    del current_user
    try:
        return await tunnel_hub.probe_agent_bandwidth(agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc))
    except ConnectionError as exc:
        raise HTTPException(status_code=400, detail=f"探测中断：{exc}")


@router.get("/agent-script")
def download_agent_script(current_user: User = Depends(get_current_user)):
    """下载设备接入助手脚本（已随 ATP-Desktop 上线退场）。"""
    del current_user
    if not settings.LEGACY_DEVICE_AGENT_ENABLED:
        raise HTTPException(
            status_code=410,
            detail="旧版 device_agent.py 反向隧道已下线，请使用 ATP-Desktop 桌面客户端接入本地设备",
        )
    if not AGENT_SCRIPT_PATH.exists():
        raise HTTPException(status_code=404, detail="Agent 脚本不存在")
    return FileResponse(
        path=str(AGENT_SCRIPT_PATH),
        media_type="text/x-python",
        filename="device_agent.py",
    )


@router.delete("/{agent_id}")
def delete_device_agent(
    agent_id: int,
    current_user: User = Depends(require_engineer),
):
    """删除离线接入点及其设备端口映射（释放隧道端口）。"""
    with Session(engine) as session:
        agent = session.scalar(select(RemoteAgent).where(RemoteAgent.id == agent_id))
        if agent is None:
            raise HTTPException(status_code=404, detail="接入点不存在")
        if tunnel_hub.is_agent_online(agent.name):
            raise HTTPException(
                status_code=400,
                detail="接入点当前在线，无法删除；请先停止 B 机上的 Agent 进程",
            )

        agent_name = str(agent.name)
        t_wid = tunnel_worker_id(agent_name, agent_id)
        operator = str(getattr(current_user, "username", "?") or "?")
        mappings = session.scalars(select(RemoteAgentDevice).where(RemoteAgentDevice.agent_id == agent_id)).all()
        released_ports = sorted(int(m.tunnel_port) for m in mappings)
        serials = [tunnel_serial(m.tunnel_port) for m in mappings]
        if serials:
            for dev in session.scalars(select(Device).where(Device.serial.in_(serials))).all():
                dev_wid = getattr(dev, "worker_id", None)
                if dev_wid is None or dev_wid == t_wid:
                    session.delete(dev)
        for mapping in mappings:
            session.delete(mapping)
        session.delete(agent)
        session.commit()

        logger.info(
            "删除远程接入点: id=%s name=%s released_ports=%s by=%s",
            agent_id,
            agent_name,
            released_ports,
            operator,
        )
        return {
            "message": f"接入点 {agent_name} 已删除",
            "released_ports": released_ports,
        }
