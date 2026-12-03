"""Alembic 环境配置"""

from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from alembic import context
import sys, os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.config import settings
from app.core.database_privileges import grant_runtime_privileges
from app.models.base import Base
from app.models.bootstrap import load_all_models

# 加载全部模型，确保 autogenerate 与运行时 metadata 一致；
# 缺模型会生成破坏性的 drop_table 迁移。
load_all_models()

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 使用同步 URL（alembic 不支持 asyncpg）
sync_url = settings.MIGRATION_DATABASE_URL.replace("postgresql+asyncpg", "postgresql+psycopg2")
config.set_main_option("sqlalchemy.url", sync_url.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline():
    context.configure(url=sync_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
            grant_runtime_privileges(
                connection,
                database_name=settings.POSTGRES_DB,
                runtime_user=settings.POSTGRES_USER,
                migration_user=settings.POSTGRES_MIGRATION_USER or settings.POSTGRES_USER,
            )


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
