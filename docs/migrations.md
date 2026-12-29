# 数据库迁移运行指南

ATP 的数据库结构以 Alembic 迁移为准。应用启动时默认不会再通过
`Base.metadata.create_all` 自动补表，避免 ORM 与迁移脚本长期双轨导致 schema drift。

编写新迁移时先阅读 [Alembic Migration Guidelines](./alembic-migration-guidelines.md)，并从
[`backend/alembic/templates/migration_template.py`](../backend/alembic/templates/migration_template.py)
复制 enum、索引、约束的标准写法。

升级到 `20261227_0101` 或更高版本前，请先按[独立 API 场景存储迁移指南](./api-scenario-storage-migration.md)备份所有副本的旧文件。替换旧容器前要完成清点，切换流量前要完成预检和导入。

## 用例执行快照

`20261227_0102` 给 `test_runs` 增加可空的加密字段 `execution_snapshot`。升级前暂停新任务，等待在途任务结束，或取消后在升级完成时重新触发。运行迁移后同步更新 API、调度进程和 Worker，确保它们沿用同一加密密钥，再恢复派发。历史报告无需回填。旧版排队任务没有可验证的快照，不能继续执行。

服务端、桌面端与回退执行沿用入队时的配置和脚本对象路径。领取时重新检查项目权限、用例状态及外部资产和数据版本。无法验证旧版本时需重新发起运行。回滚前同样要停止派发并排空任务，降级会删除快照列。

## iOS 用例类型

`20261227_0103` 为 PostgreSQL 的 `test_cases.case_type` 原生枚举补齐 `ios`，兼容旧枚举名和已有该值的库。迁移提交后即可创建、编辑和运行 iOS 用例，不需回填历史数据。降级保留枚举值和现有用例，避免重建类型或丢失数据。

`20261227_0104` 将 PostgreSQL 的 `ios_devices.status` 与模型使用的 `iosdevicestatus` 枚举对齐。升级前检查 `SELECT DISTINCT status FROM ios_devices` 的结果，支持 `online`、`offline` 和 `busy`。存在其他值时须先核对来源，迁移会中止并保留原数据。类型转换期间表会加锁，建议在暂停设备调度和上报后执行。已有相同枚举列的库无需转换。降级恢复为字符串列并保留各设备的状态。

## 套件与计划的主动取消

`20261228_0105` 为套件和计划增加终态 `cancelled`。用例表新增 `suite_cancel_requested`，记录由套件转发的停止请求。只有最终状态为取消的关联用例才会从失败待办中排除。旧用例默认保留原有分类。

升级前暂停派发，等待在途任务收尾，备份数据库。执行 `alembic upgrade head` 后同步更新 API、调度进程和 Worker 再恢复派发。旧版进程无法读取新增的枚举值。迁移仅回填有取消请求、符合旧版停止记录且未发现失败或异常租约的父运行。升级后可在任务中心按“已取消”筛选核对。

回退前同样暂停任务并停止新版进程。降级将已取消的套件和计划恢复为 `error`，保留 PostgreSQL 枚举值，删除用例的停止来源列。回退会丢失该列的记录，如需完整恢复请使用备份。

## 空库首建

本地或服务器首次准备 PostgreSQL 后，先执行：

```bash
cd backend
alembic upgrade head
```

然后再启动 backend、worker、beat、flower 等应用进程。

Docker Compose 默认包含一次性 `migrate` 服务，`backend`、`worker`、`beat`、`flower`
会等待它成功完成。直接执行即可：

```bash
docker compose up --build
```

Helm Chart 默认包含 `pre-install` / `pre-upgrade` 迁移 Job：

```bash
helm upgrade --install atp deploy/helm/atp
```

如果迁移 Job 失败，Helm 会阻止发布继续推进；查看失败 Pod 日志后再重试。

## 升级流程

1. 备份 PostgreSQL。
2. 部署前执行 `alembic upgrade head`，或让 Compose/Helm 内置迁移任务执行。
3. 确认当前 revision：

```bash
cd backend
alembic current
alembic heads
```

`alembic current` 输出应与 `alembic heads` 的 head revision 一致。

## 回滚

优先通过数据库备份回滚生产数据。若只需要回退一个迁移版本，可在确认 downgrade
逻辑安全后执行：

```bash
cd backend
alembic downgrade -1
```

涉及数据删除、字段重命名或枚举变更时，不要直接在生产执行 downgrade；先在备份库验证。

## Drift 排查

启动日志如果出现 `Alembic check` 警告，说明数据库 revision 与代码 head 不一致，或
`alembic_version` 表缺失。常用排查步骤：

```bash
cd backend
alembic current
alembic heads
alembic history --verbose
```

如果是历史环境曾经通过 `create_all` 建表但没有 `alembic_version`，不要直接 stamp。
先在临时库验证 `alembic upgrade head`，确认表、索引、枚举和约束一致后，再制定一次性
修复方案。

## 本地兜底开关

`APP_AUTO_CREATE_TABLES=true` 只保留给本地临时排障。生产、测试、CI 和共享开发环境都应
保持默认值 `false`，并显式运行 Alembic。
