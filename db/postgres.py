from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    Text,
    TypeDecorator,
    delete,
    desc,
    select,
    text,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import func

from core.config import settings
from core.guardrails import redact_pii
from core.logger import logger

LEGACY_UNOWNED_USER_ID = settings.postgres.legacy_unowned_user_id

_engine_kwargs = {"echo": False}
if settings.database_url.startswith("sqlite"):
    _engine_kwargs["connect_args"] = {"timeout": settings.postgres.sqlite_connect_timeout}

engine = create_async_engine(settings.database_url, **_engine_kwargs)
AsyncSessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


class UTCDateTime(TypeDecorator):
    """Stores UTC datetimes consistently across SQLite and PostgreSQL."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        else:
            value = value.astimezone(UTC)
        if dialect.name == "sqlite":
            return value.replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class Base(DeclarativeBase):
    pass


class ConversationHistory(Base):
    __tablename__ = "conversation_histories"
    id         = Column(Integer, primary_key=True, autoincrement=True)
    user_id    = Column(String(128), index=True, nullable=False, default=LEGACY_UNOWNED_USER_ID)
    session_id = Column(String(128), index=True)
    agent      = Column(String(50))
    role       = Column(String(20))
    content    = Column(Text)
    created_at = Column(UTCDateTime(), server_default=func.now())


class ActionLog(Base):
    __tablename__ = "action_logs"
    id         = Column(Integer, primary_key=True, autoincrement=True)
    user_id    = Column(String(128), index=True, nullable=False, default=LEGACY_UNOWNED_USER_ID)
    session_id = Column(String(128), index=True)
    agent      = Column(String(50))
    action     = Column(String(100))
    detail     = Column(Text, default="")
    status     = Column(String(20), default="success")
    created_at = Column(UTCDateTime(), server_default=func.now())


class ErrorLog(Base):
    __tablename__ = "error_logs"
    id         = Column(Integer, primary_key=True, autoincrement=True)
    user_id    = Column(String(128), index=True, nullable=False, default=LEGACY_UNOWNED_USER_ID)
    agent      = Column(String(50))
    provider   = Column(String(50))
    error      = Column(Text)
    fallback   = Column(String(50), default="")
    resolved   = Column(Boolean, default=False)
    created_at = Column(UTCDateTime(), server_default=func.now())


class PendingAction(Base):
    __tablename__ = "pending_actions"
    id           = Column(String(64), primary_key=True)
    user_id      = Column(String(128), index=True, nullable=False)
    session_id   = Column(String(128), index=True, nullable=False)
    agent        = Column(String(32), nullable=False)
    action_type  = Column(String(32), nullable=False)
    payload_json = Column(Text, nullable=False)
    preview      = Column(Text, nullable=False)
    status       = Column(String(20), nullable=False, default="pending", index=True)
    result_text  = Column(Text, default="")
    created_at   = Column(UTCDateTime(), server_default=func.now())
    expires_at   = Column(UTCDateTime(), nullable=False)
    resolved_at  = Column(UTCDateTime(), nullable=True)


async def _ensure_user_id_columns(conn):
    """Safely migrates pre-Phase-2 tables by assigning legacy unowned rows to __legacy_unowned__."""
    dialect = conn.dialect.name
    for table in ("conversation_histories", "action_logs", "error_logs"):
        if dialect == "sqlite":
            cols = (await conn.execute(text(f"PRAGMA table_info({table})"))).fetchall()
            col_names = {c[1] for c in cols}
            if "user_id" not in col_names:
                await conn.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN user_id VARCHAR(128) NOT NULL DEFAULT '{LEGACY_UNOWNED_USER_ID}'")
                )
        else:
            await conn.execute(
                text(
                    f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS user_id VARCHAR(128) NOT NULL DEFAULT '{LEGACY_UNOWNED_USER_ID}'"
                )
            )


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _ensure_user_id_columns(conn)
    logger.info("Database tables initialised")


async def close_db():
    await engine.dispose()


async def check_postgres_health() -> str:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return "ok"
    except Exception as e:
        logger.warning(f"Postgres health check failed: {e}")
        return f"error: {str(e)[:40]}"


async def get_db():
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def save_message(db: AsyncSession, user_id: str, session_id: str, agent: str, role: str, content: str):
    db.add(ConversationHistory(user_id=user_id, session_id=session_id, agent=agent, role=role, content=content))


async def load_recent_messages(
    db: AsyncSession, user_id: str, session_id: str, agent: str, limit: int | None = None
) -> list[dict]:
    lim = limit if limit is not None else settings.postgres.history_limit
    q = (
        select(ConversationHistory)
        .where(
            ConversationHistory.user_id == user_id,
            ConversationHistory.session_id == session_id,
            ConversationHistory.agent == agent,
        )
        .order_by(desc(ConversationHistory.id))
        .limit(lim)
    )
    rows = (await db.execute(q)).scalars().all()
    rows.reverse()
    return [{"role": r.role, "content": r.content} for r in rows]


async def save_action_log(
    db: AsyncSession,
    user_id: str,
    session_id: str,
    agent: str,
    action: str,
    detail: str = "",
    status: str = "success",
):
    db.add(
        ActionLog(
            user_id=user_id,
            session_id=session_id,
            agent=agent,
            action=action,
            detail=redact_pii(detail, max_len=settings.guardrails.action_detail_max_len),
            status=status,
        )
    )


async def save_error_log(
    db: AsyncSession,
    user_id: str,
    agent: str,
    provider: str,
    error: str,
    fallback: str = "",
    resolved: bool = False,
):
    db.add(
        ErrorLog(
            user_id=user_id,
            agent=agent,
            provider=provider,
            error=redact_pii(error, max_len=settings.guardrails.error_log_max_len),
            fallback=fallback,
            resolved=resolved,
        )
    )


async def clear_session_history(db: AsyncSession, user_id: str, session_id: str) -> int:
    res = await db.execute(
        delete(ConversationHistory).where(
            ConversationHistory.user_id == user_id,
            ConversationHistory.session_id == session_id,
        )
    )
    return res.rowcount or 0


async def create_pending_action(
    db: AsyncSession,
    action_id: str,
    user_id: str,
    session_id: str,
    agent: str,
    action_type: str,
    payload_json: str,
    preview: str,
    ttl_minutes: int | None = None,
) -> PendingAction:
    ttl = ttl_minutes if ttl_minutes is not None else settings.pending_action_ttl_minutes
    now = datetime.now(UTC)
    row = PendingAction(
        id=action_id,
        user_id=user_id,
        session_id=session_id,
        agent=agent,
        action_type=action_type,
        payload_json=payload_json,
        preview=preview,
        status="pending",
        created_at=now,
        expires_at=now + timedelta(minutes=ttl),
    )
    db.add(row)
    return row


async def list_pending_actions(
    db: AsyncSession, user_id: str, status_filter: str | None = None, limit: int | None = None, offset: int = 0
) -> list[PendingAction]:
    lim = limit if limit is not None else settings.rate_limit.pagination_default_limit
    q = (
        select(PendingAction)
        .where(PendingAction.user_id == user_id)
        .order_by(desc(PendingAction.created_at))
        .offset(max(0, offset))
        .limit(lim)
    )
    if status_filter:
        q = q.where(PendingAction.status == status_filter)
    return list((await db.execute(q)).scalars().all())


async def list_action_logs(
    db: AsyncSession,
    user_id: str,
    agent: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[ActionLog]:
    lim = limit if limit is not None else settings.rate_limit.pagination_default_limit
    q = (
        select(ActionLog)
        .where(ActionLog.user_id == user_id)
        .order_by(desc(ActionLog.created_at), desc(ActionLog.id))
        .offset(max(0, offset))
        .limit(lim)
    )
    if agent and agent != "all":
        q = q.where(ActionLog.agent == agent)
    return list((await db.execute(q)).scalars().all())


async def list_error_logs(
    db: AsyncSession,
    user_id: str,
    limit: int | None = None,
    offset: int = 0,
) -> list[ErrorLog]:
    lim = limit if limit is not None else settings.rate_limit.pagination_default_limit
    q = (
        select(ErrorLog)
        .where(ErrorLog.user_id == user_id)
        .order_by(desc(ErrorLog.created_at), desc(ErrorLog.id))
        .offset(max(0, offset))
        .limit(lim)
    )
    return list((await db.execute(q)).scalars().all())


async def claim_pending_action_for_execution(
    db: AsyncSession, action_id: str, user_id: str
) -> tuple[PendingAction | None, str]:
    """
    Atomically transitions a pending action from 'pending' -> 'executing' if owned by user_id
    and not expired. Returns (row, error_code) where error_code is '', 'not_found', 'expired', or 'conflict'.
    """
    now = datetime.now(UTC)
    stmt = (
        update(PendingAction)
        .where(
            PendingAction.id == action_id,
            PendingAction.user_id == user_id,
            PendingAction.status == "pending",
            PendingAction.expires_at > now,
        )
        .values(status="executing", resolved_at=now)
    )
    res = await db.execute(stmt)
    if (res.rowcount or 0) == 1:
        await db.commit()
        row = (
            await db.execute(
                select(PendingAction).where(PendingAction.id == action_id, PendingAction.user_id == user_id)
            )
        ).scalar_one()
        return row, ""

    existing = (
        await db.execute(
            select(PendingAction).where(PendingAction.id == action_id, PendingAction.user_id == user_id)
        )
    ).scalar_one_or_none()
    if existing is None:
        return None, "not_found"
    if existing.status == "pending" and existing.expires_at <= now:
        await db.execute(
            update(PendingAction)
            .where(PendingAction.id == action_id, PendingAction.user_id == user_id, PendingAction.status == "pending")
            .values(status="expired", resolved_at=now)
        )
        await db.commit()
        return None, "expired"
    if existing.status == "expired":
        return None, "expired"
    return None, "conflict"


async def finalize_pending_action(
    db: AsyncSession, action_id: str, user_id: str, status: str, result_text: str
):
    await db.execute(
        update(PendingAction)
        .where(PendingAction.id == action_id, PendingAction.user_id == user_id)
        .values(status=status, result_text=result_text, resolved_at=datetime.now(UTC))
    )
    await db.commit()


async def cancel_pending_action(db: AsyncSession, action_id: str, user_id: str) -> tuple[PendingAction | None, str]:
    now = datetime.now(UTC)
    res = await db.execute(
        update(PendingAction)
        .where(
            PendingAction.id == action_id,
            PendingAction.user_id == user_id,
            PendingAction.status == "pending",
        )
        .values(status="cancelled", resolved_at=now)
    )
    if (res.rowcount or 0) == 1:
        await db.commit()
        row = (
            await db.execute(
                select(PendingAction).where(PendingAction.id == action_id, PendingAction.user_id == user_id)
            )
        ).scalar_one()
        return row, ""

    existing = (
        await db.execute(
            select(PendingAction).where(PendingAction.id == action_id, PendingAction.user_id == user_id)
        )
    ).scalar_one_or_none()
    if existing is None:
        return None, "not_found"
    return None, "conflict"


async def clear_user_pending_actions(db: AsyncSession, user_id: str, session_id: str) -> int:
    res = await db.execute(
        delete(PendingAction).where(
            PendingAction.user_id == user_id,
            PendingAction.session_id == session_id,
        )
    )
    return res.rowcount or 0


async def purge_expired_logs(db: AsyncSession, retention_days: int | None = None) -> int:
    days = retention_days if retention_days is not None else settings.log_retention_days
    if days <= 0:
        return 0
    cutoff = datetime.now(UTC) - timedelta(days=days)
    r1 = await db.execute(delete(ActionLog).where(ActionLog.created_at < cutoff))
    r2 = await db.execute(delete(ErrorLog).where(ErrorLog.created_at < cutoff))
    return (r1.rowcount or 0) + (r2.rowcount or 0)
