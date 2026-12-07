# 启动配置中心

ATP 的启动配置由仓库根目录 `.env` 提供，后端、Celery Worker、Beat 和前端分别在启动时读取其中的变量。配置页不会热更新正在运行的进程，修改后需要导出 `.env` 并重启相关服务。

## UI 入口

以管理员登录前端后，打开：

```text
系统管理 → 启动配置
http://127.0.0.1:5173/system/startup-config
```

页面支持：

- Docker Compose：使用 `postgres`、`redis`、`minio` 服务名
- 远端基础设施：填写实际 Linux 主机地址（例如当前环境的 `192.168.3.196`）；源码不固化环境地址
- 恢复 `.env.example` 示例值
- 在浏览器本地保存草稿
- 复制或下载完整 `.env`

草稿只保存在当前浏览器的 `localStorage`，不会上传到 ATP 后端。生产密钥仍应使用组织认可的密钥管理方式，并限制 `.env` 文件权限。

## 配置分组

Web 录制默认在后端进程内启动可见 Chromium，适合 Windows 本地联调。Windows 也可以将 `WEB_RECORDER_MODE=worker`，此时 `local-dev.cmd up` 会自动托管独立的 `python -m app.web_recording_worker` 进程；Windows 桌面模式不需要填写 `WEB_RECORDER_DISPLAY`。多副本或 Linux 部署可将 `WEB_RECORDER_MODE=worker`，再通过 Compose/Helm 启动独立 Worker；API 通过 Redis 路由会话，不依赖副本粘性。Linux Worker 必须配置可访问的 X display（例如 `WEB_RECORDER_DISPLAY=:99`）。Worker 心跳过期后，API 会拒绝新会话并返回明确的“没有可用录制 Worker”提示，不会留下无法控制的会话。

完整的 Compose、Helm 和故障排查说明见 [`docs/web-recording-worker.md`](web-recording-worker.md)。

页面与 `.env.example`、后端 `backend/app/core/config.py` 对齐；配置数量由契约测试动态校验：

### 基础设施

`POSTGRES_HOST`、`POSTGRES_PORT`、`POSTGRES_CONNECT_TIMEOUT_SECONDS`、`POSTGRES_DB`、`POSTGRES_USER`、`POSTGRES_PASSWORD`、`POSTGRES_MIGRATION_USER`、`POSTGRES_MIGRATION_PASSWORD`、`REDIS_HOST`、`REDIS_PORT`、`REDIS_USERNAME`、`REDIS_PASSWORD`、`REDIS_CONNECT_TIMEOUT_SECONDS`、`MINIO_HOST`、`MINIO_PORT`、`MINIO_ROOT_USER`、`MINIO_ROOT_PASSWORD`、`MINIO_ACCESS_KEY`、`MINIO_SECRET_KEY`、`MINIO_BUCKET`、`MINIO_CONNECT_TIMEOUT_SECONDS`、`MINIO_READ_TIMEOUT_SECONDS`

其中三个 `*_CONNECT_TIMEOUT_SECONDS` 默认值均为 `5`，取值范围为 `1-120` 秒，分别限制 PostgreSQL、Redis 和 MinIO 的连接等待时间；`MINIO_READ_TIMEOUT_SECONDS` 默认 `60` 秒、范围 `1-3600` 秒，专门覆盖大文件/多段对象上传和读取，避免用短连接超时误判 APK、录像或报告上传失败。PostgreSQL 超时还覆盖 Backend 的 Alembic 启动检查和数据库初始化。远端档案会将 `POSTGRES_HOST`、`POSTGRES_USER`、`MINIO_HOST` 和 `MINIO_ROOT_USER` 设置为占位符，必须替换为目标主机的真实连接信息后才能通过必填检查；源码不预置任何特定环境的用户名或地址。

生产环境可将 `POSTGRES_MIGRATION_USER/POSTGRES_MIGRATION_PASSWORD` 成对配置为仅供 Alembic 使用的 DDL 身份；留空时兼容复用运行账号。Redis 使用 ACL 时填写 `REDIS_USERNAME`，留空则使用 `default` 用户。MinIO 客户端优先使用成对的 `MINIO_ACCESS_KEY/MINIO_SECRET_KEY`，用于 bucket 级应用身份；留空时回退到 legacy `MINIO_ROOT_*` 字段。页面会将不完整的可选凭据对标记为未就绪，浏览器草稿不会保存迁移密码、MinIO Secret 或其他敏感字段。

### 应用与安全

`APP_ENV`、`APP_SECRET_KEY`、`APP_ACCESS_TOKEN_EXPIRE_MINUTES`、`APP_REFRESH_TOKEN_EXPIRE_DAYS`、`APP_CORS_ORIGINS`、`APP_AUTH_COOKIE_SECURE`、`APP_AUTH_COOKIE_SAMESITE`、`APP_AUTO_CREATE_TABLES`、`FIRST_ADMIN_USERNAME`、`FIRST_ADMIN_PASSWORD`、`FIRST_ADMIN_EMAIL`、`WEBHOOK_API_KEY`、`ENCRYPTION_KEY`

### 任务执行与设备

五类长任务的数据库租约由 `EXECUTION_RUN_LEASE_TTL_SECONDS`（默认 90 秒）、`EXECUTION_RUN_LEASE_HEARTBEAT_SECONDS`（默认 30 秒）和 `EXECUTION_RUN_LEASE_RECONCILE_INTERVAL_SECONDS`（默认 60 秒）控制。心跳线程实际续期间隔会自动限制在 TTL 的三分之一以内，配置修改后需同时重启执行 Worker 和 Maintenance Worker/Beat。

`CELERY_QUEUES`、`WORKER_METRICS_PORT`、`FILE_RETENTION_DAYS`、`STALE_PENDING_CLEANUP_ENABLED`、`STALE_PENDING_TIMEOUT_MINUTES`、`STALE_PENDING_CLEANUP_INTERVAL_SECONDS`、`RUN_CLEANUP_ENABLED`、`RUN_RETENTION_DAYS`、`RUN_CLEANUP_BATCH_SIZE`、`NOTIFICATION_DELIVERY_CLEANUP_ENABLED`、`NOTIFICATION_DELIVERY_RETENTION_DAYS`、`AUDIT_LOG_CLEANUP_ENABLED`、`AUDIT_LOG_RETENTION_DAYS`、`ADB_SCAN_ENABLED`、`ADB_SCAN_INTERVAL`、`ADB_SCAN_MODE`、`ANDROID_WORKER_ID`、`ANDROID_WORKER_QUEUE`、`ANDROID_WORKER_REGISTRY_PREFIX`、`ANDROID_WORKER_HEARTBEAT_SECONDS`、`ANDROID_WORKER_TTL_SECONDS`、`ADB_RECONNECT_ENABLED`、`ADB_RECONNECT_MAX_ATTEMPTS`、`ADB_RECONNECT_BACKOFF_MS`、`ADB_HEARTBEAT_ENABLED`、`ADB_HEARTBEAT_INTERVAL_SEC`、`ADB_HEARTBEAT_FAILURE_THRESHOLD`、`CASE_SNAPSHOT_MAX_PER_CASE`、`MOCK_STANDALONE_PORT`、`WEB_RECORDER_MODE`、`WEB_RECORDER_WORKER_QUEUE_PREFIX`、`WEB_RECORDER_WORKER_ID`、`WEB_RECORDER_WORKER_MAX_SESSIONS`、`WEB_RECORDER_WORKER_HEARTBEAT_SECONDS`、`WEB_RECORDER_WORKER_TTL_SECONDS`、`WEB_RECORDER_COMMAND_TIMEOUT_SECONDS`、`WEB_RECORDER_REPLY_TTL_SECONDS`、`WEB_RECORDER_SESSION_TTL_SECONDS`、`WEB_RECORDER_DISPLAY`，以及性能指标采样、性能节点和性能执行器配置。

其中 `ANDROID_WORKER_ID` 只在远端 Android 执行主机的 Worker 进程中填写；留空表示不注册。填写后 Worker 启动即注册节点并通过 Redis TTL 心跳显示在设备页；`startup.cmd` 不再提供 Android 专用档案，启动方式见 [`android-windows-worker.md`](android-windows-worker.md)。

注意：`CELERY_CONCURRENCY` 已从启动配置页、`.env.example`、Compose 与 Helm `config` 中移除，页面不再生成它——没有任何启动入口读取该变量：Compose、Helm、Dockerfile 与 Windows/macOS 脚本的 Worker 启动命令都是 `--pool=solo`，`--concurrency` 要么不传、要么在 Windows 专用 Worker 脚本里写死为 1，后端代码也不引用它。实际并发通过增加 Worker 副本（或独立队列的专用 Worker）实现。

### 通知、AI 与观测

`SMTP_HOST`、`SMTP_PORT`、`SMTP_USER`、`SMTP_PASSWORD`、`SMTP_FROM`、`SMTP_SSL`、`SMTP_TLS`、`AI_HEALING_ENABLED`、`AI_HEALING_TIMEOUT_SECONDS`、`AI_HEALING_DAILY_LIMIT`、`AI_HEALING_CACHE_TTL_SECONDS`、`AI_HEALING_FEW_SHOT_ENABLED`、`AI_HEALING_FEW_SHOT_TOP_N`、`AI_HEALING_VISION_ENABLED`、`AI_HEALING_VISION_DAILY_LIMIT`、`AI_HEALING_APPLY_ENABLED`、`PERFORMANCE_TARGET_ALLOWLIST`、`PERFORMANCE_MAX_VUS`、`PERFORMANCE_MAX_DURATION_SECONDS`、`RATE_LIMIT_LOGIN`、`RATE_LIMIT_WEBHOOK`、`LOG_LEVEL`、`SLOW_QUERY_LOG_ENABLED`、`SLOW_QUERY_THRESHOLD_MS`、`STORAGE_ALERT_SIZE_GB`、`STORAGE_ALERT_INTERVAL_SECONDS`、`STORAGE_ALERT_MAX_SCAN_OBJECTS`、`DASHBOARD_ALERT_DEFAULT_SUPPRESS_MIN`、`DB_BACKUP_ENABLED`、`DB_BACKUP_RETAIN_DAILY`、`DB_BACKUP_RETAIN_WEEKLY`、`DB_BACKUP_PREFIX`、`OTEL_EXPORTER_OTLP_ENDPOINT`、`OTEL_SERVICE_NAME`、`OTEL_TRACES_SAMPLER`、`OTEL_TRACES_SAMPLER_ARG`、`JAEGER_UI_URL`、`VITE_BACKEND_ORIGIN`

## 建议启动顺序

1. 在配置页选择预设并填写真实密码、密钥和跨域来源。
2. 下载 `.env`，替换仓库根目录的 `.env`。
3. 先确认 PostgreSQL、Redis、MinIO 可达，再执行 `alembic upgrade head`。
4. 重启 Backend、Worker、Beat 和前端；检查 `http://127.0.0.1:8000/health`。

管理员页面和 Windows 全量冒烟会在登录后调用 `/api/v1/health/dependencies`，逐项检查 PostgreSQL、Redis、MinIO；该诊断接口只允许管理员访问，因为它会实际发起基础设施连接。任一基础设施不可用时，冒烟会在后续文件传输、Worker 和报告检查前明确失败，并将结果写入脱敏报告。公开存活检查仍使用 `/health`。

本机 Docker 启动、Windows 连接远端基础设施以及多档案选择式启动的完整命令见 [`windows-local-run.md`](windows-local-run.md)。也可以直接执行根目录的 `startup.cmd` 进入启动方式选择。
