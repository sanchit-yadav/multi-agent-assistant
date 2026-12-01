from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text, delete, desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import func

from core.config import settings
from core.logger import logger

engine = create_async_engine(settings.database_url, echo=False)
AsyncSessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class ConversationHistory(Base):
    __tablename__ = "conversation_histories"
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(128), index=True)
    agent = Column(String(50))
    role = Column(String(20))
    content = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ActionLog(Base):
    __tablename__ = "action_logs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String(128), index=True)
    agent = Column(String(50))
    action = Column(String(100))
    detail = Column(Text, default="")
    status = Column(String(20), default="success")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ErrorLog(Base):
    __tablename__ = "error_logs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    agent = Column(String(50))
    provider = Column(String(50))
    error = Column(Text)
    fallback = Column(String(50), default="")
    resolved = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables initialised")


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


async def save_message(db: AsyncSession, session_id: str, agent: str, role: str, content: str):
    db.add(ConversationHistory(session_id=session_id, agent=agent, role=role, content=content))


async def load_recent_messages(db: AsyncSession, session_id: str, agent: str, limit: int = 20) -> list[dict]:
    q = (
        select(ConversationHistory)
        .where(ConversationHistory.session_id == session_id, ConversationHistory.agent == agent)
        .order_by(desc(ConversationHistory.id))
        .limit(limit)
    )
    rows = (await db.execute(q)).scalars().all()
    rows.reverse()
    return [{"role": r.role, "content": r.content} for r in rows]


async def save_action_log(
    db: AsyncSession, session_id: str, agent: str, action: str, detail: str = "", status: str = "success"
):
    db.add(ActionLog(session_id=session_id, agent=agent, action=action, detail=detail, status=status))


async def save_error_log(
    db: AsyncSession, agent: str, provider: str, error: str, fallback: str = "", resolved: bool = False
):
    db.add(ErrorLog(agent=agent, provider=provider, error=error, fallback=fallback, resolved=resolved))


async def clear_session_history(db: AsyncSession, session_id: str):
    await db.execute(delete(ConversationHistory).where(ConversationHistory.session_id == session_id))
