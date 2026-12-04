"""Public, non-sensitive runtime identity for ATP server and desktop clients."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings

router = APIRouter(prefix="/runtime", tags=["运行模式"])

SERVER_FEATURES = [
    "api",
    "web",
    "android",
    "web_recording",
    "graphql",
    "websocket",
    "grpc",
    "suites",
    "plans",
    "requirements",
    "defects",
    "assets",
    "knowledge",
    "ai_generation",
    "hermes",
    "performance",
    "ios",
    "schedules",
    "nodes",
]


@router.get("/capabilities")
def get_runtime_capabilities() -> dict:
    features = list(SERVER_FEATURES)
    android_agent_enabled = bool(getattr(settings, "ANDROID_AGENT_ENABLED", True))
    if android_agent_enabled:
        features.append("android_agent")
    return {
        "mode": "server",
        "features": features,
        "group_execution": "configurable",
        "group_cancellation": "server",
        "schedule": True,
        "android_agent": android_agent_enabled,
        "adb_scan_mode": str(getattr(settings, "ADB_SCAN_MODE", "local") or "local").strip().lower(),
        "android_multi_node_enabled": bool(getattr(settings, "ANDROID_MULTI_NODE_ENABLED", False)),
    }


class RuntimeIdentity(BaseModel):
    mode: str
    database: str
    storage: str
    execution: str
    adb_scan_mode: str = "local"
    android_multi_node_enabled: bool = False


@router.get("", response_model=RuntimeIdentity)
def get_runtime_identity() -> RuntimeIdentity:
    return RuntimeIdentity(
        mode="server",
        database="postgresql",
        storage="minio",
        execution="celery",
        adb_scan_mode=str(getattr(settings, "ADB_SCAN_MODE", "local") or "local").strip().lower(),
        android_multi_node_enabled=bool(getattr(settings, "ANDROID_MULTI_NODE_ENABLED", False)),
    )
