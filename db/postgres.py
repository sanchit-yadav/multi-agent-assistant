import math
import ssl
from datetime import UTC, datetime, timedelta

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    delete,
    desc,
    select,
    text,
    update,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool
from sqlalchemy.sql import func

from core.config import settings
from core.guardrails import redact_pii
from core.logger import logger

LEGACY_UNOWNED_USER_ID = settings.postgres.legacy_unowned_user_id


def _build_engine_kwargs(database_url: str | None = None) -> dict:
    kwargs: dict = {"echo": False}
    db_url = database_url or settings.database_url
    if db_url.startswith("sqlite"):
        kwargs["connect_args"] = {"timeout": settings.postgres.sqlite_connect_timeout}
        return kwargs
    if "asyncpg" in db_url:
        if settings.app_env == "test":
            kwargs["poolclass"] = NullPool
        ssl_mode = settings.postgres.ssl_mode.strip().lower()
        if ssl_mode == "disable":
            kwargs["connect_args"] = {"ssl": False}
        elif ssl_mode in ("require", "verify-ca", "verify-full"):
            ctx = ssl.create_default_context()
            if ssl_mode == "require":
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            kwargs["connect_args"] = {"ssl": ctx}
    return kwargs


_engine_kwargs = _build_engine_kwargs()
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
    request_id = Column(String(64), index=True, nullable=False, default="-", server_default="-")
    client_ip  = Column(String(64), nullable=False, default="", server_default="")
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
    request_id   = Column(String(64), index=True, nullable=False, default="-", server_default="-")
    client_ip    = Column(String(64), nullable=False, default="", server_default="")
    created_at   = Column(UTCDateTime(), server_default=func.now())
    expires_at   = Column(UTCDateTime(), nullable=False)
    resolved_at  = Column(UTCDateTime(), nullable=True)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("user_id", "endpoint", "idempotency_key", name="uq_idempotency_user_ep_key"),
    )
    id              = Column(Integer, primary_key=True, autoincrement=True)
    user_id         = Column(String(128), index=True, nullable=False)
    endpoint        = Column(String(64), nullable=False)
    idempotency_key = Column(String(128), nullable=False)
    request_hash    = Column(String(64), nullable=False)
    status          = Column(String(20), nullable=False, default="in_progress", server_default="in_progress")
    status_code     = Column(Integer, nullable=False, default=200, server_default="200")
    response_json   = Column(Text, nullable=False, default="", server_default="")
    created_at      = Column(UTCDateTime(), server_default=func.now())
    expires_at      = Column(UTCDateTime(), index=True, nullable=False)


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (UniqueConstraint("user_id", "session_id", name="uq_chat_sessions_user_session"),)
    id         = Column(Integer, primary_key=True, autoincrement=True)
    user_id    = Column(String(128), index=True, nullable=False)
    session_id = Column(String(128), index=True, nullable=False)
    title      = Column(String(256), nullable=False, default="")
    created_at = Column(UTCDateTime(), server_default=func.now())
    updated_at = Column(UTCDateTime(), server_default=func.now())


class UsageEvent(Base):
    __tablename__ = "usage_events"
    id               = Column(Integer, primary_key=True, autoincrement=True)
    user_id          = Column(String(128), index=True, nullable=False)
    session_id       = Column(String(128), index=True, nullable=False)
    request_id       = Column(String(64), index=True, nullable=False, default="-")
    agent            = Column(String(50), index=True, nullable=False)
    provider         = Column(String(50), nullable=False)
    model            = Column(String(120), nullable=False)
    latency_ms       = Column(Integer, nullable=False, default=0)
    fallback_used    = Column(Boolean, nullable=False, default=False)
    success          = Column(Boolean, nullable=False, default=True)
    input_tokens     = Column(Integer, nullable=False, default=0)
    output_tokens    = Column(Integer, nullable=False, default=0)
    total_tokens     = Column(Integer, nullable=False, default=0)
    tokens_estimated = Column(Boolean, nullable=False, default=True)
    cost_usd         = Column(Float, nullable=False, default=0.0)
    created_at       = Column(UTCDateTime(), index=True, server_default=func.now())


async def _ensure_user_id_columns(conn):
    """Safely migrates legacy SQLite/Postgres tables when started without running alembic."""
    dialect = conn.dialect.name
    alters = [
        ("conversation_histories", "user_id", f"VARCHAR(128) NOT NULL DEFAULT '{LEGACY_UNOWNED_USER_ID}'"),
        ("action_logs", "user_id", f"VARCHAR(128) NOT NULL DEFAULT '{LEGACY_UNOWNED_USER_ID}'"),
        ("error_logs", "user_id", f"VARCHAR(128) NOT NULL DEFAULT '{LEGACY_UNOWNED_USER_ID}'"),
        ("action_logs", "request_id", "VARCHAR(64) NOT NULL DEFAULT '-'"),
        ("action_logs", "client_ip", "VARCHAR(64) NOT NULL DEFAULT ''"),
        ("pending_actions", "request_id", "VARCHAR(64) NOT NULL DEFAULT '-'"),
        ("pending_actions", "client_ip", "VARCHAR(64) NOT NULL DEFAULT ''"),
    ]
    for table, col, ddl in alters:
        if dialect == "sqlite":
            cols = (await conn.execute(text(f"PRAGMA table_info({table})"))).fetchall()
            col_names = {c[1] for c in cols}
            if col not in col_names:
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
        else:
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {ddl}"))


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
    request_id: str = "-",
    client_ip: str = "",
):
    db.add(
        ActionLog(
            user_id=user_id,
            session_id=session_id,
            agent=agent,
            action=action,
            detail=redact_pii(detail, max_len=settings.guardrails.action_detail_max_len),
            status=status,
            request_id=request_id or "-",
            client_ip=client_ip or "",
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
    request_id: str = "-",
    client_ip: str = "",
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
        request_id=request_id or "-",
        client_ip=client_ip or "",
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
    r3 = await db.execute(delete(UsageEvent).where(UsageEvent.created_at < cutoff))
    return (r1.rowcount or 0) + (r2.rowcount or 0) + (r3.rowcount or 0)


async def upsert_chat_session(
    db: AsyncSession, user_id: str, session_id: str, title_candidate: str = ""
) -> ChatSession:
    now = datetime.now(UTC)
    existing = (
        await db.execute(
            select(ChatSession).where(ChatSession.user_id == user_id, ChatSession.session_id == session_id)
        )
    ).scalar_one_or_none()
    cap = settings.observability.session_title_max_length
    clean_candidate = " ".join((title_candidate or "").split())[:cap]
    if existing is not None:
        existing.updated_at = now
        if not existing.title and clean_candidate:
            existing.title = clean_candidate
        return existing
    row = ChatSession(
        user_id=user_id,
        session_id=session_id,
        title=clean_candidate or session_id,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    return row


async def _collect_session_summaries(db: AsyncSession, user_id: str) -> dict[str, dict]:
    agg_q = (
        select(
            ConversationHistory.session_id,
            func.count(ConversationHistory.id),
            func.min(ConversationHistory.created_at),
            func.max(ConversationHistory.created_at),
        )
        .where(ConversationHistory.user_id == user_id)
        .group_by(ConversationHistory.session_id)
    )
    agg_rows = (await db.execute(agg_q)).all()

    agents_q = (
        select(ConversationHistory.session_id, ConversationHistory.agent)
        .where(ConversationHistory.user_id == user_id)
        .distinct()
    )
    agents_map: dict[str, list[str]] = {}
    for sid, agent in (await db.execute(agents_q)).all():
        if sid and agent:
            agents_map.setdefault(sid, []).append(agent)

    session_rows = (
        await db.execute(select(ChatSession).where(ChatSession.user_id == user_id))
    ).scalars().all()
    by_sid: dict[str, dict] = {}

    for row in session_rows:
        by_sid[row.session_id] = {
            "session_id": row.session_id,
            "title": row.title or row.session_id,
            "message_count": 0,
            "agents_used": sorted(agents_map.get(row.session_id, [])),
            "created_at": row.created_at,
            "last_message_at": row.updated_at or row.created_at,
        }

    for sid, msg_count, first_at, last_at in agg_rows:
        if not sid:
            continue
        cur = by_sid.get(sid)
        if cur is None:
            by_sid[sid] = {
                "session_id": sid,
                "title": sid,
                "message_count": int(msg_count or 0),
                "agents_used": sorted(agents_map.get(sid, [])),
                "created_at": first_at,
                "last_message_at": last_at or first_at,
            }
        else:
            cur["message_count"] = int(msg_count or 0)
            if first_at and (cur["created_at"] is None or first_at < cur["created_at"]):
                cur["created_at"] = first_at
            if last_at and (cur["last_message_at"] is None or last_at > cur["last_message_at"]):
                cur["last_message_at"] = last_at

    return by_sid


def _format_session_summary(item: dict) -> dict:
    created = item.get("created_at")
    last_dt = item.get("last_message_at") or created
    return {
        "session_id": item["session_id"],
        "title": item["title"],
        "message_count": item["message_count"],
        "agents_used": item["agents_used"],
        "created_at": created.isoformat() if created else "",
        "last_message_at": last_dt.isoformat() if last_dt else "",
    }


async def list_user_sessions(
    db: AsyncSession, user_id: str, limit: int | None = None, offset: int = 0
) -> tuple[list[dict], int]:
    lim = limit if limit is not None else settings.rate_limit.pagination_default_limit
    summaries = list((await _collect_session_summaries(db, user_id)).values())
    summaries.sort(
        key=lambda x: (x.get("last_message_at") or datetime.min.replace(tzinfo=UTC), x["session_id"]),
        reverse=True,
    )
    total = len(summaries)
    sliced = summaries[max(0, offset) : max(0, offset) + lim]
    return [_format_session_summary(s) for s in sliced], total


async def rename_chat_session(
    db: AsyncSession, user_id: str, session_id: str, new_title: str
) -> dict | None:
    summaries = await _collect_session_summaries(db, user_id)
    if session_id not in summaries:
        return None
    row = (
        await db.execute(
            select(ChatSession).where(ChatSession.user_id == user_id, ChatSession.session_id == session_id)
        )
    ).scalar_one_or_none()
    now = datetime.now(UTC)
    clean_title = new_title.strip()[: settings.observability.session_title_max_length]
    if row is None:
        row = ChatSession(
            user_id=user_id,
            session_id=session_id,
            title=clean_title,
            created_at=summaries[session_id].get("created_at") or now,
            updated_at=now,
        )
        db.add(row)
    else:
        row.title = clean_title
        row.updated_at = now
    summaries[session_id]["title"] = clean_title
    summaries[session_id]["last_message_at"] = now
    return _format_session_summary(summaries[session_id])


async def list_session_messages(
    db: AsyncSession,
    user_id: str,
    session_id: str,
    limit: int | None = None,
    offset: int = 0,
) -> tuple[list[dict], str, int]:
    lim = limit if limit is not None else settings.rate_limit.pagination_default_limit
    total = (
        await db.execute(
            select(func.count(ConversationHistory.id)).where(
                ConversationHistory.user_id == user_id,
                ConversationHistory.session_id == session_id,
            )
        )
    ).scalar_one()

    rows = (
        await db.execute(
            select(ConversationHistory)
            .where(ConversationHistory.user_id == user_id, ConversationHistory.session_id == session_id)
            .order_by(ConversationHistory.id.asc())
            .offset(max(0, offset))
            .limit(lim)
        )
    ).scalars().all()

    sess_row = (
        await db.execute(
            select(ChatSession).where(ChatSession.user_id == user_id, ChatSession.session_id == session_id)
        )
    ).scalar_one_or_none()

    title = sess_row.title if sess_row and sess_row.title else ""
    msgs = [
        {
            "id": r.id,
            "agent": r.agent or "",
            "role": r.role or "",
            "content": r.content or "",
            "created_at": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]
    return msgs, title, int(total or 0)


async def delete_chat_session(db: AsyncSession, user_id: str, session_id: str) -> int:
    res = await db.execute(
        delete(ChatSession).where(ChatSession.user_id == user_id, ChatSession.session_id == session_id)
    )
    return res.rowcount or 0


async def save_usage_event(
    db: AsyncSession,
    *,
    user_id: str,
    session_id: str,
    request_id: str,
    agent: str,
    provider: str,
    model: str,
    latency_ms: int,
    fallback_used: bool,
    success: bool,
    input_tokens: int,
    output_tokens: int,
    total_tokens: int,
    tokens_estimated: bool,
    cost_usd: float,
) -> UsageEvent:
    row = UsageEvent(
        user_id=user_id,
        session_id=session_id,
        request_id=request_id or "-",
        agent=agent,
        provider=provider,
        model=model,
        latency_ms=max(0, int(latency_ms)),
        fallback_used=bool(fallback_used),
        success=bool(success),
        input_tokens=max(0, int(input_tokens)),
        output_tokens=max(0, int(output_tokens)),
        total_tokens=max(0, int(total_tokens)),
        tokens_estimated=bool(tokens_estimated),
        cost_usd=max(0.0, float(cost_usd)),
        created_at=datetime.now(UTC),
    )
    db.add(row)
    return row


def _percentile_ms(sorted_values: list[int], percentile: int) -> int:
    if not sorted_values:
        return 0
    idx = max(0, min(len(sorted_values) - 1, math.ceil((percentile / 100.0) * len(sorted_values)) - 1))
    return sorted_values[idx]


async def get_metrics_summary(db: AsyncSession, user_id: str, window_days: int | None = None) -> dict:
    days = window_days if window_days is not None else settings.observability.metrics_default_window_days
    cutoff = datetime.now(UTC) - timedelta(days=days)
    rows = (
        await db.execute(
            select(UsageEvent).where(UsageEvent.user_id == user_id, UsageEvent.created_at >= cutoff)
        )
    ).scalars().all()

    precision = settings.observability.telemetry_cost_precision
    grouped: dict[str, list[UsageEvent]] = {}
    for r in rows:
        grouped.setdefault(r.agent, []).append(r)

    by_agent: dict[str, dict] = {}
    for agent_key, items in sorted(grouped.items()):
        lats = sorted(int(i.latency_ms or 0) for i in items)
        req_count = len(items)
        succ_count = sum(1 for i in items if i.success)
        fb_count = sum(1 for i in items if i.fallback_used)
        in_tok = sum(int(i.input_tokens or 0) for i in items)
        out_tok = sum(int(i.output_tokens or 0) for i in items)
        tot_tok = sum(int(i.total_tokens or 0) for i in items)
        cost = round(sum(float(i.cost_usd or 0.0) for i in items), precision)
        est_count = sum(1 for i in items if i.tokens_estimated)
        by_agent[agent_key] = {
            "request_count": req_count,
            "success_count": succ_count,
            "fallback_count": fb_count,
            "fallback_rate": round(fb_count / req_count, 4) if req_count else 0.0,
            "avg_latency_ms": round(sum(lats) / req_count, 2) if req_count else 0.0,
            "p50_latency_ms": _percentile_ms(lats, 50),
            "p95_latency_ms": _percentile_ms(lats, 95),
            "p99_latency_ms": _percentile_ms(lats, 99),
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total_tokens": tot_tok,
            "cost_usd": cost,
            "tokens_estimated_count": est_count,
        }

    total_reqs = len(rows)
    total_fb = sum(1 for r in rows if r.fallback_used)
    est_reqs = sum(1 for r in rows if r.tokens_estimated)
    return {
        "window_days": days,
        "total_requests": total_reqs,
        "fallback_count": total_fb,
        "fallback_rate": round(total_fb / total_reqs, 4) if total_reqs else 0.0,
        "total_input_tokens": sum(int(r.input_tokens or 0) for r in rows),
        "total_output_tokens": sum(int(r.output_tokens or 0) for r in rows),
        "total_tokens": sum(int(r.total_tokens or 0) for r in rows),
        "total_cost_usd": round(sum(float(r.cost_usd or 0.0) for r in rows), precision),
        "has_estimated_tokens": est_reqs > 0,
        "actual_requests_count": total_reqs - est_reqs,
        "estimated_requests_count": est_reqs,
        "by_agent": by_agent,
    }


async def export_user_data(db: AsyncSession, user_id: str) -> dict:
    summaries = list((await _collect_session_summaries(db, user_id)).values())
    summaries.sort(
        key=lambda x: (x.get("last_message_at") or datetime.min.replace(tzinfo=UTC), x["session_id"]),
        reverse=True,
    )

    msg_rows = (
        await db.execute(
            select(ConversationHistory)
            .where(ConversationHistory.user_id == user_id)
            .order_by(ConversationHistory.id.asc())
        )
    ).scalars().all()

    pa_rows = (
        await db.execute(
            select(PendingAction)
            .where(PendingAction.user_id == user_id)
            .order_by(PendingAction.created_at.asc())
        )
    ).scalars().all()

    act_rows = (
        await db.execute(
            select(ActionLog).where(ActionLog.user_id == user_id).order_by(ActionLog.id.asc())
        )
    ).scalars().all()

    err_rows = (
        await db.execute(
            select(ErrorLog).where(ErrorLog.user_id == user_id).order_by(ErrorLog.id.asc())
        )
    ).scalars().all()

    usage_rows = (
        await db.execute(
            select(UsageEvent).where(UsageEvent.user_id == user_id).order_by(UsageEvent.id.asc())
        )
    ).scalars().all()

    return {
        "sessions": [_format_session_summary(s) for s in summaries],
        "messages": [
            {
                "id": m.id,
                "session_id": m.session_id or "",
                "agent": m.agent or "",
                "role": m.role or "",
                "content": m.content or "",
                "created_at": m.created_at.isoformat() if m.created_at else "",
            }
            for m in msg_rows
        ],
        "pending_actions": [
            {
                "id": p.id,
                "session_id": p.session_id,
                "agent": p.agent,
                "action_type": p.action_type,
                "preview": p.preview,
                "status": p.status,
                "result_text": p.result_text or "",
                "created_at": p.created_at.isoformat() if p.created_at else "",
                "expires_at": p.expires_at.isoformat() if p.expires_at else "",
                "resolved_at": p.resolved_at.isoformat() if p.resolved_at else "",
            }
            for p in pa_rows
        ],
        "action_logs": [
            {
                "id": a.id,
                "session_id": a.session_id or "",
                "agent": a.agent or "",
                "action": a.action or "",
                "detail": a.detail or "",
                "status": a.status or "",
                "created_at": a.created_at.isoformat() if a.created_at else "",
            }
            for a in act_rows
        ],
        "error_logs": [
            {
                "id": e.id,
                "agent": e.agent or "",
                "provider": e.provider or "",
                "error": e.error or "",
                "fallback": e.fallback or "",
                "resolved": bool(e.resolved),
                "created_at": e.created_at.isoformat() if e.created_at else "",
            }
            for e in err_rows
        ],
        "usage_events": [
            {
                "id": u.id,
                "session_id": u.session_id,
                "request_id": u.request_id,
                "agent": u.agent,
                "provider": u.provider,
                "model": u.model,
                "latency_ms": u.latency_ms,
                "fallback_used": u.fallback_used,
                "success": u.success,
                "input_tokens": u.input_tokens,
                "output_tokens": u.output_tokens,
                "total_tokens": u.total_tokens,
                "tokens_estimated": u.tokens_estimated,
                "cost_usd": u.cost_usd,
                "created_at": u.created_at.isoformat() if u.created_at else "",
            }
            for u in usage_rows
        ],
    }


async def delete_all_user_data(db: AsyncSession, user_id: str) -> dict[str, int]:
    r_hist = await db.execute(delete(ConversationHistory).where(ConversationHistory.user_id == user_id))
    r_sess = await db.execute(delete(ChatSession).where(ChatSession.user_id == user_id))
    r_pa = await db.execute(delete(PendingAction).where(PendingAction.user_id == user_id))
    r_act = await db.execute(delete(ActionLog).where(ActionLog.user_id == user_id))
    r_err = await db.execute(delete(ErrorLog).where(ErrorLog.user_id == user_id))
    r_usage = await db.execute(delete(UsageEvent).where(UsageEvent.user_id == user_id))
    r_idem = await db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.user_id == user_id))
    return {
        "db_history": r_hist.rowcount or 0,
        "db_sessions": r_sess.rowcount or 0,
        "db_pending_actions": r_pa.rowcount or 0,
        "db_action_logs": r_act.rowcount or 0,
        "db_error_logs": r_err.rowcount or 0,
        "db_usage_events": r_usage.rowcount or 0,
        "db_idempotency_keys": r_idem.rowcount or 0,
    }


async def acquire_idempotency_key(
    user_id: str, endpoint: str, key: str, request_hash: str
) -> tuple[str, IdempotencyRecord | None]:
    """
    Atomically claims an Idempotency-Key for execution in an isolated transaction.
    Returns ('acquired', row) | ('replay', row) | ('conflict', None) | ('in_progress', None).
    """
    now = datetime.now(UTC)
    exp = now + timedelta(seconds=settings.auth.idempotency_ttl_seconds)
    lock_cutoff = now - timedelta(seconds=settings.auth.idempotency_lock_ttl_seconds)

    for _ in range(2):
        async with AsyncSessionLocal() as db:
            row = IdempotencyRecord(
                user_id=user_id,
                endpoint=endpoint,
                idempotency_key=key,
                request_hash=request_hash,
                status="in_progress",
                status_code=200,
                response_json="",
                created_at=now,
                expires_at=exp,
            )
            db.add(row)
            try:
                await db.commit()
                await db.refresh(row)
                return "acquired", row
            except IntegrityError:
                await db.rollback()

            existing = (
                await db.execute(
                    select(IdempotencyRecord).where(
                        IdempotencyRecord.user_id == user_id,
                        IdempotencyRecord.endpoint == endpoint,
                        IdempotencyRecord.idempotency_key == key,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                continue

            if existing.expires_at <= now or (existing.status == "in_progress" and existing.created_at <= lock_cutoff):
                await db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.id == existing.id))
                await db.commit()
                continue

            if existing.request_hash != request_hash:
                return "conflict", None
            if existing.status == "completed":
                return "replay", existing
            return "in_progress", None

    return "in_progress", None


async def complete_idempotency_key(record_id: int, status_code: int, response_json: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(
            update(IdempotencyRecord)
            .where(IdempotencyRecord.id == record_id)
            .values(status="completed", status_code=status_code, response_json=response_json)
        )
        await db.commit()


async def release_idempotency_key(record_id: int) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.id == record_id))
        await db.commit()
