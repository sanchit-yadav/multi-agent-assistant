import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from core.config import settings
from core.logger import logger
from core.pydantic_schemas import ChatRequest, ChatResponse, HealthResponse
from core.guardrails import validate_user_input
from core.orchestrator import run_graph
from db.postgres import init_db, get_db
from db.redis_client import get_rate_limit_count, increment_rate_limit

MAX_REQUESTS_PER_HOUR = 50

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Starting [{settings.app_env}]")
    await init_db()
    try:
        from db.qdrant_client import ensure_collection
        await ensure_collection()
    except Exception as e:
        logger.warning(f"Qdrant init skipped: {e}")
    yield
    logger.info("Shutting down")

app = FastAPI(title="Multi-Agent Assistant", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

async def check_rate_limit(session_id: str = "default"):
    count = await get_rate_limit_count(session_id)
    if count >= MAX_REQUESTS_PER_HOUR:
        raise HTTPException(status_code=429, detail=f"Rate limit: {MAX_REQUESTS_PER_HOUR} req/hour.")
    return session_id

@app.get("/health", response_model=HealthResponse)
async def health():
    services = {"api": "ok", "postgres": "unknown", "redis": "unknown"}
    try:
        from db.redis_client import get_redis
        await (await get_redis()).ping()
        services["redis"] = "ok"
    except Exception as e:
        services["redis"] = f"error: {str(e)[:40]}"
    try:
        from db.postgres import engine
        from sqlalchemy import text
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        services["postgres"] = "ok"
    except Exception as e:
        services["postgres"] = f"error: {str(e)[:40]}"
    return HealthResponse(status="ok", env=settings.app_env, services=services)

@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, session_id: str = Depends(check_rate_limit)):
    start = time.perf_counter()
    is_valid, clean, guard_msg = validate_user_input(request.message)
    if not is_valid:
        raise HTTPException(status_code=400, detail=guard_msg)
    await increment_rate_limit(session_id)
    try:
        state = await run_graph(clean, session_id=session_id)
    except Exception as e:
        logger.error(f"Graph error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    return ChatResponse(
        reply=state.get("agent_output", "No response."),
        agent_name=state.get("step1_agent", state.get("current_agent", "unknown")),
        provider="Groq / Gemini", latency_ms=int((time.perf_counter()-start)*1000),
        collaborated=bool(state.get("step2_agent")),
        step1_agent=state.get("step1_agent"), step2_agent=state.get("step2_agent"),
    )

@app.get("/logs/actions")
async def get_action_logs(agent: str = None, limit: int = 50, db=Depends(get_db)):
    from sqlalchemy import select, desc
    from db.postgres import ActionLog
    q = select(ActionLog).order_by(desc(ActionLog.created_at)).limit(limit)
    if agent and agent != "all":
        q = q.where(ActionLog.agent == agent)
    rows = (await db.execute(q)).scalars().all()
    return [{"agent":r.agent,"action":r.action,"detail":r.detail,"status":r.status,
             "timestamp":r.created_at.isoformat() if r.created_at else ""} for r in rows]

@app.get("/logs/errors")
async def get_error_logs(limit: int = 50, db=Depends(get_db)):
    from sqlalchemy import select, desc
    from db.postgres import ErrorLog
    rows = (await db.execute(select(ErrorLog).order_by(desc(ErrorLog.created_at)).limit(limit))).scalars().all()
    return [{"agent":r.agent,"provider":r.provider,"error":r.error,"fallback":r.fallback,
             "resolved":r.resolved,"timestamp":r.created_at.isoformat() if r.created_at else ""} for r in rows]

@app.delete("/memory/{session_id}")
async def clear_memory(session_id: str):
    from db.redis_client import get_redis
    r = await get_redis()
    keys = await r.keys(f"memory:{session_id}:*")
    if keys: await r.delete(*keys)
    return {"message": f"Memory cleared for session {session_id}"}