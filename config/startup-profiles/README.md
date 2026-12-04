# 启动配置档案

这些文件只提供启动模板，不包含真实密码。先复制需要的模板，并填写实际值：

```powershell
Copy-Item .\config\startup-profiles\local-all.env.example .\config\startup-profiles\local-all.env
Copy-Item .\config\startup-profiles\remote-infra.env.example .\config\startup-profiles\remote-infra.env
Copy-Item .\config\startup-profiles\performance-agent.env.example .\config\startup-profiles\performance-agent.env
```

实际 `.env` 文件已加入 `.gitignore`。使用 `remote-infra` 时，数据库、Redis、MinIO 地址和加密密钥必须与公网 ATP 后端匹配；本地 USB 真机接入统一使用 `ATP-Desktop` 桌面客户端（纯 HTTPS 协议，不再启动外置 Android Celery Worker 脚本）。

Web 录制默认是 `WEB_RECORDER_MODE=local`。如需在 Windows 上把浏览器会话拆到独立进程，将 `local-all.env` 或 `remote-infra.env` 中的该值改为 `worker`；`local-dev.cmd up` 会自动启动并托管 Web Recording Worker。API 与 Worker 的 Redis 地址、队列前缀必须一致。

`performance-agent.env.example` 用于只启动 Windows 性能 Worker。它会自动注册 `PERFORMANCE_NODE_ID`、刷新节点心跳并只消费 `PERFORMANCE_NODE_QUEUE`，建议使用 `performance.worker-a` 这类独立队列，避免抢走共享 `performance` 队列中的未绑定任务。节点页面的名称、执行器、容量和出口白名单仍以页面配置为准；环境文件主要用于 Worker 身份和队列对齐。
