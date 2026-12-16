import asyncio
import logging
from logging.config import fileConfig

from sqlalchemy import inspect, pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from core.config import settings
from db.postgres import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _get_url() -> str:
    configured = (config.get_main_option("sqlalchemy.url") or "").strip()
    if configured and configured != "sqlite+aiosqlite:///./agent.db":
        return configured
    return settings.database_url


def run_migrations_offline() -> None:
    url = _get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
    )

    with context.begin_transaction():
        context.run_migrations()


def _ensure_index_exists(connection: Connection, table: str, index_name: str, column: str) -> None:
    inspector = inspect(connection)
    existing = {idx.get("name") for idx in inspector.get_indexes(table)}
    if index_name not in existing:
        connection.execute(text(f"CREATE INDEX {index_name} ON {table} ({column})"))


def _bootstrap_legacy_schema_if_needed(connection: Connection) -> None:
    """Stamp a pre-Alembic database with its matching baseline revision before upgrading."""
    mig_ctx = context.get_context()
    fn = mig_ctx.opts.get("fn")
    if not callable(fn) or fn.__name__ != "upgrade" or mig_ctx.script is None:
        return
    if mig_ctx.get_current_heads():
        return

    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    v1_tables = {"conversation_histories", "action_logs", "error_logs", "pending_actions"}
    if not (v1_tables <= tables):
        return

    baseline_rev = "0001_initial_schema"
    v2_tables = {"chat_sessions", "usage_events"}
    if v2_tables <= tables:
        baseline_rev = "0002_sessions_and_telemetry"
        action_cols = {col["name"] for col in inspector.get_columns("action_logs")}
        pending_cols = {col["name"] for col in inspector.get_columns("pending_actions")}
        if (
            "idempotency_keys" in tables
            and {"request_id", "client_ip"} <= action_cols
            and {"request_id", "client_ip"} <= pending_cols
        ):
            _ensure_index_exists(connection, "action_logs", "ix_action_logs_request_id", "request_id")
            _ensure_index_exists(connection, "pending_actions", "ix_pending_actions_request_id", "request_id")
            baseline_rev = "0003_audit_and_idempotency"

    logging.getLogger("alembic.env").info(
        "Detected pre-Alembic schema without alembic_version; stamping %s before upgrade.",
        baseline_rev,
    )
    mig_ctx.stamp(mig_ctx.script, baseline_rev)


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",
    )

    with context.begin_transaction():
        with context.get_context().begin_transaction(_per_migration=True):
            _bootstrap_legacy_schema_if_needed(connection)
        context.run_migrations()


async def run_async_migrations() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _get_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    connectable = config.attributes.get("connection", None)
    if connectable is not None:
        do_run_migrations(connectable)
        return
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
