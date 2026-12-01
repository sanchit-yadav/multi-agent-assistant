from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import Column, String, Text, DateTime, Integer, Boolean
from sqlalchemy.sql import func
from core.config import settings
from core.logger import logger

engine = create_async_engine(settings.database_url, echo=settings.is_development)
AsyncSessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

class Base(DeclarativeBase): pass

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