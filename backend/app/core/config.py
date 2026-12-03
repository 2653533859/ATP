from functools import lru_cache
import os
from pathlib import Path
from typing import Self
from urllib.parse import quote

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_REPOSITORY_ENV_FILE = (
    _BACKEND_ROOT.parent / ".env" if (_BACKEND_ROOT.parent / "backend").is_dir() else _BACKEND_ROOT / ".env"
)
_LOCAL_PROFILE_KEYS = frozenset(
    {
        "ATP_LOCAL_MODE",
        "ATP_LOCAL_DATA_DIR",
        "APP_ENV",
        "APP_SECRET_KEY",
        "APP_CORS_ORIGINS",
        "APP_AUTH_COOKIE_SECURE",
        "APP_AUTH_COOKIE_SAMESITE",
        "APP_AUTO_CREATE_TABLES",
        "FIRST_ADMIN_USERNAME",
        "FIRST_ADMIN_PASSWORD",
        "FIRST_ADMIN_EMAIL",
        "ENCRYPTION_KEY",
        "ADB_SCAN_ENABLED",
        "ADB_SERVER_SOCKET",
        "LOCAL_DEVICE_MONITOR_ENABLED",
        "PERFORMANCE_NODE_ENABLED",
        "PERFORMANCE_EXECUTORS",
        "WEB_BROWSER_POOLING_ENABLED",
        "WEB_BROWSER_POOL_MAX_CONTEXTS",
        "CLOUD_SYNC_ENABLED",
        "CLOUD_SYNC_URL",
        "CLOUD_SYNC_API_KEY",
        "REMOTE_NODE_SSH_HOST",
        "REMOTE_NODE_SSH_PORT",
        "REMOTE_NODE_SSH_USER",
        "REMOTE_NODE_SSH_KEY_FILE",
        "REMOTE_NODE_SSH_KNOWN_HOSTS",
        "REMOTE_NODE_TUNNEL_PORT",
    }
)


# 默认值与 .env.example 示例值；APP_ENV=production 时拒绝以这些值启动（P0-2）
_PLACEHOLDER_APP_SECRET_KEYS = frozenset(
    {"dev-secret-key-change-in-production", "change_this_to_a_random_secret_key_at_least_32_chars"}
)
_PLACEHOLDER_WEBHOOK_API_KEYS = frozenset(
    {"atp-webhook-key-change-in-production", "change_this_to_a_random_webhook_key"}
)


class Settings(BaseSettings):
    # Pydantic loads dotenv files in order, so the working directory must be last
    # to keep its values authoritative. The absolute fallback handles both the
    # source checkout (repo/.env) and the backend container (/app/.env).
    model_config = SettingsConfigDict(env_file=(str(_REPOSITORY_ENV_FILE), ".env"), extra="ignore")

    # App
    APP_ENV: str = "development"
    APP_SECRET_KEY: str = "dev-secret-key-change-in-production"
    APP_ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    APP_REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    APP_CORS_ORIGINS: str = "http://localhost:5173,http://localhost:80"
    # 反代后取 X-Forwarded-For 首个地址作为限流键；仅当入口可信时开启。
    TRUST_PROXY_HEADERS: bool = False
    # 显式覆盖限流存储；留空时生产用 Redis、开发/测试用内存。
    RATE_LIMIT_STORAGE_URI: str = ""
    APP_AUTH_COOKIE_SECURE: bool = False
    APP_AUTH_COOKIE_SAMESITE: str = "lax"
    APP_AUTO_CREATE_TABLES: bool = False
    LEGACY_DEVICE_AGENT_ENABLED: bool = False
    ATP_LOCAL_MODE: bool = False
    CLOUD_SYNC_ENABLED: bool = False
    CLOUD_SYNC_URL: str = ""
    CLOUD_SYNC_API_KEY: str = ""
    REMOTE_NODE_SSH_HOST: str = ""
    REMOTE_NODE_SSH_PORT: int = 22
    REMOTE_NODE_SSH_USER: str = ""
    REMOTE_NODE_SSH_KEY_FILE: str = ""
    REMOTE_NODE_SSH_KNOWN_HOSTS: str = ""
    REMOTE_NODE_TUNNEL_PORT: int = 18000
    ATP_LOCAL_DATA_DIR: str = ".local-data"

    # Database
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "atp"
    POSTGRES_USER: str = "atp"
    POSTGRES_PASSWORD: str = "atp_password_change_me"
    # Optional DDL owner used only by Alembic. Empty values keep the legacy
    # single-role deployment compatible.
    POSTGRES_MIGRATION_USER: str = ""
    POSTGRES_MIGRATION_PASSWORD: str = ""
    POSTGRES_CONNECT_TIMEOUT_SECONDS: int = Field(default=5, ge=1, le=120)

    # Redis
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_USERNAME: str = ""
    REDIS_PASSWORD: str = ""
    REDIS_CONNECT_TIMEOUT_SECONDS: int = Field(default=5, ge=1, le=120)

    # MinIO
    MINIO_HOST: str = "localhost"
    MINIO_PORT: int = 9000
    MINIO_ROOT_USER: str = "minioadmin"
    MINIO_ROOT_PASSWORD: str = "minio_password_change_me"
    # Preferred bucket-scoped application credentials. The legacy ROOT names
    # remain as fallbacks so existing deployments do not break.
    MINIO_ACCESS_KEY: str = ""
    MINIO_SECRET_KEY: str = ""
    MINIO_BUCKET: str = "atp"
    MINIO_CONNECT_TIMEOUT_SECONDS: int = Field(default=5, ge=1, le=120)
    # Large APK/video multipart uploads may need more than the short connect timeout.
    MINIO_READ_TIMEOUT_SECONDS: int = Field(default=60, ge=1, le=3600)
    # Lifecycle is reconciled only by the explicit ops command/Helm hook, never
    # during normal API startup. Expiration rules must use a scoped prefix.
    MINIO_LIFECYCLE_ABORT_INCOMPLETE_DAYS: int = Field(default=1, ge=1, le=3650)
    MINIO_LIFECYCLE_EXPIRATION_RULES_JSON: str = "[]"

    # First admin
    FIRST_ADMIN_USERNAME: str = "admin"
    FIRST_ADMIN_PASSWORD: str = "Admin@123456"
    FIRST_ADMIN_EMAIL: str = "admin@example.com"
    DEFAULT_USER_INITIAL_PASSWORD: str = ""

    # ADB
    ADB_SCAN_ENABLED: bool = True  # 设为 False 可关闭定时扫描（纯 Web 测试环境）
    ADB_SCAN_INTERVAL: int = 15  # 设备扫描间隔（秒）
    ADB_SCAN_MODE: str = "local"  # local=当前进程扫描；worker=投递到 mobile_special 队列
    ADB_SERVER_SOCKET: str = ""  # 远程 ADB Server 地址（例如 "tcp:172.16.102.195:5037"），为空则连本机
    # Windows 本地模式没有 Celery Beat：后端进程内定期扫描 ADB、刷新设备状态并回收过期租约。
    # 与 ADB_SCAN_ENABLED 分开，因为已有本地档案里写的是 ADB_SCAN_ENABLED=false（当时本地模式不扫描）。
    LOCAL_DEVICE_MONITOR_ENABLED: bool = True
    # Windows Android Worker 注册信息；留空时普通 Worker 不会伪装成 Android Agent
    ANDROID_MULTI_NODE_ENABLED: bool = False
    ANDROID_LOCAL_OWNER_ID: str = "local"
    ANDROID_WORKER_ID: str = ""
    ANDROID_WORKER_QUEUE: str = "mobile_special"
    ANDROID_WORKER_REGISTRY_PREFIX: str = "atp:android-worker"
    ANDROID_WORKER_HEARTBEAT_SECONDS: int = 15
    ANDROID_WORKER_TTL_SECONDS: int = 45
    ANDROID_WORKER_OFFLINE_GRACE_SECONDS: int = 15
    # 仅绑定 127.0.0.1 的只读身份回环端口，供同机浏览器自动识别当前电脑的 Android Worker；设为 0 关闭
    ANDROID_WORKER_LOCAL_IDENTITY_PORT: int = 17321
    # ADB 自愈：执行器检测设备不可达时是否自动 disconnect/connect 重试（仅对 ip:port serial 生效）
    ADB_RECONNECT_ENABLED: bool = True
    ADB_RECONNECT_MAX_ATTEMPTS: int = 3  # ensure_reachable 总尝试次数（含首次）
    ADB_RECONNECT_BACKOFF_MS: str = "200,800,2000"  # 每次重试前退避（逗号分隔毫秒）
    # ADB 心跳监控：长任务（perf/stability/fluency/pytest）执行期间周期探测设备
    ADB_HEARTBEAT_ENABLED: bool = True
    ADB_HEARTBEAT_INTERVAL_SEC: int = 15
    ADB_HEARTBEAT_FAILURE_THRESHOLD: int = 2  # 连续 N 次失败后判定掉线并触发回调

    # CI/CD Webhook
    WEBHOOK_API_KEY: str = "atp-webhook-key-change-in-production"

    # SMTP 邮件通知
    SMTP_HOST: str = ""
    SMTP_PORT: int = 465
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_SSL: bool = True
    SMTP_TLS: bool = False

    # Encryption
    ENCRYPTION_KEY: str = ""  # Fernet key; leave empty to auto-derive from APP_SECRET_KEY

    # File retention
    FILE_RETENTION_DAYS: int = 30  # MinIO 中截图/报告文件保留天数
    STALE_PENDING_CLEANUP_ENABLED: bool = True
    STALE_PENDING_TIMEOUT_MINUTES: int = 120
    STALE_PENDING_CLEANUP_INTERVAL_SECONDS: int = 600
    EXECUTION_COMMAND_TIMEOUT_MINUTES: int = Field(default=15, ge=1, le=1440)
    EXECUTION_COMMAND_RECONCILE_INTERVAL_SECONDS: int = Field(default=600, ge=60, le=86400)
    EXECUTION_RUN_LEASE_TTL_SECONDS: int = Field(default=90, ge=30, le=3600)
    EXECUTION_RUN_LEASE_HEARTBEAT_SECONDS: int = Field(default=30, ge=5, le=1200)
    EXECUTION_RUN_LEASE_RECONCILE_INTERVAL_SECONDS: int = Field(default=60, ge=30, le=3600)
    # Run retention (终态运行记录清理)
    RUN_CLEANUP_ENABLED: bool = True
    RUN_RETENTION_DAYS: int = 90
    RUN_CLEANUP_BATCH_SIZE: int = 500
    # Notification delivery history retention
    NOTIFICATION_DELIVERY_CLEANUP_ENABLED: bool = True
    NOTIFICATION_DELIVERY_RETENTION_DAYS: int = Field(default=30, ge=1, le=3650)
    # Audit log retention is opt-in because audit records may be subject to compliance retention.
    AUDIT_LOG_CLEANUP_ENABLED: bool = False
    AUDIT_LOG_RETENTION_DAYS: int = Field(default=365, ge=1, le=3650)
    # Storage alert (MinIO 使用率告警)
    STORAGE_ALERT_SIZE_GB: float = 0.0  # 0 表示关闭告警
    STORAGE_ALERT_INTERVAL_SECONDS: int = 3600
    # 单次告警扫描的最大对象数；超过即放弃本次计算（保护 MinIO list_objects 性能）
    STORAGE_ALERT_MAX_SCAN_OBJECTS: int = 100000
    # Dashboard alert suppression default; individual rules can override.
    DASHBOARD_ALERT_DEFAULT_SUPPRESS_MIN: int = 60

    # Rate limiting
    RATE_LIMIT_LOGIN: str = "5/minute"
    RATE_LIMIT_WEBHOOK: str = "30/minute"

    # Logging
    LOG_LEVEL: str = ""  # DEBUG/INFO/WARNING/ERROR; 留空按 APP_ENV 自动选择

    # Slow query / Celery timeout 告警
    SLOW_QUERY_LOG_ENABLED: bool = True
    SLOW_QUERY_THRESHOLD_MS: int = 1000

    # Worker 进程 Prometheus 指标端点（0 = 关闭；默认 9091）
    # backend 进程通过 /metrics 暴露指标；Celery worker 是独立进程，
    # 通过 prometheus_client.start_http_server(WORKER_METRICS_PORT) 暴露指标
    WORKER_METRICS_PORT: int = 9091
    # 当前 worker 实例监听的 Celery 队列，逗号分隔。默认监听全部队列，生产可按队列拆分 worker。
    CELERY_QUEUES: str = "default,android,mobile_special,ios,ai,maintenance,performance"
    # Keep "default" for backwards compatibility. Deployments sharing a
    # broker with older Workers should assign an isolated Web execution queue.
    WEB_EXECUTION_QUEUE: str = "default"
    # API, GraphQL, WebSocket, and gRPC cases can use a deployment-specific
    # queue when multiple ATP releases share the same broker.
    PROTOCOL_EXECUTION_QUEUE: str = "default"
    SUITE_CHILD_TASK_TIMEOUT_SECONDS: int = 3600
    # 单个矩阵执行任务内同时运行的变体上限，避免一次拉起过多浏览器/设备会话。
    MATRIX_MAX_CONCURRENCY: int = 2

    # Performance Center guardrails
    PERFORMANCE_TARGET_ALLOWLIST: str = ""  # comma-separated hostnames; empty = allow all
    PERFORMANCE_MAX_VUS: int = 50
    PERFORMANCE_MAX_DURATION_SECONDS: int = 900
    PERFORMANCE_METRICS_ENABLED: bool = True
    PERFORMANCE_METRICS_INTERVAL_SECONDS: float = 5.0
    PERFORMANCE_METRICS_MAX_SAMPLES: int = 7200
    PERFORMANCE_MINIO_INVENTORY_INTERVAL_SECONDS: int = 30
    # Performance load-injector node identity and local guardrails.
    PERFORMANCE_NODE_ENABLED: bool = True
    PERFORMANCE_NODE_ID: str = ""
    PERFORMANCE_NODE_NAME: str = ""
    PERFORMANCE_NODE_QUEUE: str = "performance"
    PERFORMANCE_NODE_MAX_VUS: int = 0
    PERFORMANCE_NODE_MAX_CONCURRENCY: int = 0
    PERFORMANCE_NODE_EGRESS_ALLOWLIST: str = ""
    PERFORMANCE_NODE_HEARTBEAT_TIMEOUT_SECONDS: int = 90
    # Comma-separated load injectors advertised by an explicit performance worker.
    PERFORMANCE_EXECUTORS: str = "k6,locust,grpc"

    # Web recorder. local keeps the existing in-process Windows development path;
    # worker routes browser commands through Redis to an independent recorder process.
    WEB_RECORDER_MODE: str = "local"
    WEB_RECORDER_WORKER_QUEUE_PREFIX: str = "atp:web-recording:commands"
    WEB_RECORDER_WORKER_ID: str = ""
    WEB_RECORDER_WORKER_MAX_SESSIONS: int = 2
    WEB_RECORDER_WORKER_HEARTBEAT_SECONDS: int = 5
    WEB_RECORDER_WORKER_TTL_SECONDS: int = 20
    WEB_RECORDER_COMMAND_TIMEOUT_SECONDS: int = 45
    WEB_RECORDER_REPLY_TTL_SECONDS: int = 60
    WEB_RECORDER_SESSION_TTL_SECONDS: int = 3600
    # Web recorder display (Linux remote deployments need an accessible X display)
    WEB_RECORDER_DISPLAY: str = ""
    # Playwright 浏览器实例池化复用（阶段二性能优化，生产环境下开启）
    WEB_BROWSER_POOLING_ENABLED: bool = False
    # 单个池化浏览器累计分配的上下文数上限（生命周期计数，不随释放递减），达到后整进程回收重建
    WEB_BROWSER_POOL_MAX_CONTEXTS: int = 50

    # Case snapshot retention
    CASE_SNAPSHOT_MAX_PER_CASE: int = 50

    # Mock standalone port (>0 启用独立 FastAPI 子应用监听独立端口，仅含 /mock 路由)
    # 当前实现保留为部署形态预留，启用方式见 docs/mock-standalone.md（待编写）
    MOCK_STANDALONE_PORT: int = 0

    # PostgreSQL 自动备份（F.2）
    DB_BACKUP_ENABLED: bool = False  # 默认关闭，运维侧按需启用
    DB_BACKUP_RETAIN_DAILY: int = 7  # 日备保留天数
    DB_BACKUP_RETAIN_WEEKLY: int = 4  # 周备保留份数
    DB_BACKUP_PREFIX: str = "pg-backups"  # MinIO 对象前缀

    # P3.A AI 用例自愈：失败 step 异步诊断（依赖项目 ai_llm_config 已配置）
    AI_HEALING_ENABLED: bool = True  # 启用后失败 step 自动入队 LLM 诊断（需项目配置 AI LLM）
    AI_HEALING_TIMEOUT_SECONDS: int = 60  # LLM 调用超时，避免诊断任务长时间挂起
    AI_HEALING_DAILY_LIMIT: int = 100  # 每日 LLM 调用上限（0 = 不限）；超限走 skipped
    AI_HEALING_CACHE_TTL_SECONDS: int = 3600  # 相同错误特征缓存复用 TTL（0 = 关闭缓存）
    AI_HEALING_FEW_SHOT_ENABLED: bool = True  # 高质量历史示例注入 prompt
    AI_HEALING_FEW_SHOT_TOP_N: int = 3  # 同错误特征最多注入的示例数
    AI_HEALING_VISION_ENABLED: bool = False  # 多模态截图诊断总开关
    AI_HEALING_VISION_DAILY_LIMIT: int = 50  # 每日带图 LLM 调用上限（0 = 不限）
    # iter5 phase 2：人审通过的结构化 patch 写回用例（快照+审计+可选回归）。
    # 默认关闭——这是唯一会修改用例数据的自愈路径，须显式开启后 apply 接口才生效。
    AI_HEALING_APPLY_ENABLED: bool = False

    # Android 自然语言自动化独立开关（M4/A42 灰度与安全回退）
    # 关闭后拒绝创建或启动新会话，存量会话仅允许安全暂停、取消与留存证据查看
    ANDROID_AGENT_ENABLED: bool = True

    # OpenTelemetry / Jaeger
    # OTEL_EXPORTER_OTLP_ENDPOINT 留空时跳过 OTel 初始化（向后兼容纯 trace_id 模式）
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""
    OTEL_SERVICE_NAME: str = "atp-backend"
    OTEL_TRACES_SAMPLER: str = "parentbased_traceidratio"
    OTEL_TRACES_SAMPLER_ARG: float = 0.1
    # Jaeger UI 基础 URL，前端展示"在 Jaeger 中打开"链接时使用；为空则不显示按钮
    JAEGER_UI_URL: str = ""
    JAEGER_QUERY_URL: str = ""

    @model_validator(mode="after")
    def sync_adb_env(self) -> Self:
        socket_str = self.ADB_SERVER_SOCKET.strip()
        if socket_str:
            os.environ["ADB_SERVER_SOCKET"] = socket_str
            if socket_str.startswith("tcp:"):
                raw = socket_str[4:]
                if ":" in raw:
                    host, port = raw.split(":", 1)
                    os.environ["ANDROID_ADB_SERVER_HOST"] = host
                    os.environ["ANDROID_ADB_SERVER_PORT"] = port
                else:
                    os.environ["ANDROID_ADB_SERVER_HOST"] = raw
        return self

    @model_validator(mode="after")
    def validate_auth_cookie_settings(self) -> Self:
        samesite = self.APP_AUTH_COOKIE_SAMESITE.strip().lower()
        if samesite not in {"lax", "strict", "none"}:
            raise ValueError("APP_AUTH_COOKIE_SAMESITE must be one of lax, strict, none")
        if samesite == "none" and not self.APP_AUTH_COOKIE_SECURE:
            raise ValueError("APP_AUTH_COOKIE_SECURE must be true when APP_AUTH_COOKIE_SAMESITE=none")
        self.APP_AUTH_COOKIE_SAMESITE = samesite
        return self

    @model_validator(mode="after")
    def validate_split_credentials(self) -> Self:
        if bool(self.POSTGRES_MIGRATION_USER) != bool(self.POSTGRES_MIGRATION_PASSWORD):
            raise ValueError("POSTGRES_MIGRATION_USER and POSTGRES_MIGRATION_PASSWORD must be configured together")
        if bool(self.MINIO_ACCESS_KEY) != bool(self.MINIO_SECRET_KEY):
            raise ValueError("MINIO_ACCESS_KEY and MINIO_SECRET_KEY must be configured together")
        return self

    @model_validator(mode="after")
    def validate_local_profile(self) -> Self:
        if self.ATP_LOCAL_MODE and (
            self.APP_ENV != "local"
            or self.APP_SECRET_KEY == "dev-secret-key-change-in-production"
            or self.FIRST_ADMIN_PASSWORD == "Admin@123456"
        ):
            raise ValueError("local profile requires APP_ENV=local and private app/admin secrets")
        return self

    @model_validator(mode="after")
    def validate_production_secrets(self) -> Self:
        """生产环境禁止使用默认/示例密钥启动，避免 JWT 签名与 Webhook 凭据可被猜测。"""
        if self.ATP_LOCAL_MODE or self.APP_ENV != "production":
            return self
        if self.APP_SECRET_KEY in _PLACEHOLDER_APP_SECRET_KEYS:
            raise ValueError("APP_ENV=production requires a private APP_SECRET_KEY; default/placeholder value rejected")
        if self.WEBHOOK_API_KEY in _PLACEHOLDER_WEBHOOK_API_KEYS:
            raise ValueError(
                "APP_ENV=production requires a private WEBHOOK_API_KEY; default/placeholder value rejected"
            )
        if len(self.APP_SECRET_KEY) < 32:
            raise ValueError("APP_ENV=production requires APP_SECRET_KEY with at least 32 characters")
        if len(self.WEBHOOK_API_KEY) < 24:
            raise ValueError("APP_ENV=production requires WEBHOOK_API_KEY with at least 24 characters")
        return self

    @property
    def DATABASE_URL(self) -> str:
        if self.ATP_LOCAL_MODE:
            return f"sqlite+aiosqlite:///{self.LOCAL_DATABASE_PATH.as_posix()}"
        user = quote(self.POSTGRES_USER, safe="")
        password = quote(self.POSTGRES_PASSWORD, safe="")
        return (
            f"postgresql+asyncpg://{user}:{password}" f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def MIGRATION_DATABASE_URL(self) -> str:
        if self.ATP_LOCAL_MODE:
            return self.SYNC_DATABASE_URL
        user = quote(self.POSTGRES_MIGRATION_USER or self.POSTGRES_USER, safe="")
        password = quote(self.POSTGRES_MIGRATION_PASSWORD or self.POSTGRES_PASSWORD, safe="")
        return (
            f"postgresql+asyncpg://{user}:{password}" f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def LOCAL_DATA_PATH(self) -> Path:
        configured = Path(self.ATP_LOCAL_DATA_DIR).expanduser()
        return (configured if configured.is_absolute() else _BACKEND_ROOT.parent / configured).resolve()

    @property
    def LOCAL_DATABASE_PATH(self) -> Path:
        return self.LOCAL_DATA_PATH / "atp.sqlite3"

    @property
    def SYNC_DATABASE_URL(self) -> str:
        if self.ATP_LOCAL_MODE:
            return f"sqlite+pysqlite:///{self.LOCAL_DATABASE_PATH.as_posix()}"
        return self.DATABASE_URL.replace("+asyncpg", "+psycopg2")

    def redis_url(self, db: int) -> str:
        if self.ATP_LOCAL_MODE:
            raise RuntimeError("Redis is unavailable in Windows local mode")
        username = quote(self.REDIS_USERNAME, safe="")
        password = quote(self.REDIS_PASSWORD, safe="")
        if username:
            auth = f"{username}:{password}@"
        elif password:
            auth = f":{password}@"
        else:
            auth = ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{db}"

    @property
    def CELERY_BROKER_URL(self) -> str:
        return "memory://" if self.ATP_LOCAL_MODE else self.redis_url(0)

    @property
    def CELERY_RESULT_BACKEND(self) -> str:
        return "cache+memory://" if self.ATP_LOCAL_MODE else self.redis_url(1)

    @property
    def MINIO_CLIENT_ACCESS_KEY(self) -> str:
        return self.MINIO_ACCESS_KEY or self.MINIO_ROOT_USER

    @property
    def MINIO_CLIENT_SECRET_KEY(self) -> str:
        return self.MINIO_SECRET_KEY or self.MINIO_ROOT_PASSWORD

    @property
    def CORS_ORIGINS(self) -> list[str]:
        return [o.strip() for o in self.APP_CORS_ORIGINS.split(",")]

    @property
    def ACCESS_COOKIE_NAME(self) -> str:
        return "atp_local_access_token" if self.ATP_LOCAL_MODE else "atp_access_token"

    @property
    def REFRESH_COOKIE_NAME(self) -> str:
        return "atp_local_refresh_token" if self.ATP_LOCAL_MODE else "atp_refresh_token"


class _IsolatedLocalSettings(Settings):
    @classmethod
    def settings_customise_sources(
        cls, settings_cls, init_settings, env_settings, dotenv_settings, file_secret_settings
    ):
        return (init_settings,)


@lru_cache
def get_settings() -> Settings:
    # The Windows launcher supplies the isolated local profile through process
    # environment variables. Never merge the repository/server dotenv into it.
    local_mode = os.environ.get("ATP_LOCAL_MODE", "").strip().lower() in {"1", "true", "yes", "on"}
    if local_mode:
        values = {key: os.environ[key] for key in _LOCAL_PROFILE_KEYS if key in os.environ}
        # Only explicitly allowed values enter this model. BaseSettings' env,
        # dotenv and file-secret sources are disabled even when inherited
        # process variables happen to use a matching prefix.
        return _IsolatedLocalSettings.model_validate(values)
    return Settings()


settings = get_settings()
