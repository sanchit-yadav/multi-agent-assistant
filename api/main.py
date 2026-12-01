import json
import time
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, select, text

from core.config import settings
from core.guardrails import validate_user_input
from core.logger import logger
from core.orchestrator import run_graph, stream_graph
from core.pydantic_schemas import ChatRequest, ChatResponse, HealthResponse
from db.postgres import (
    ActionLog,
    AsyncSessionLocal,
    ErrorLog,
    clear_session_history,
    engine,
    get_db,
    init_db,
    save_action_log,
    save_error_log,
    save_message,
)
from db.qdrant_client import check_qdrant_health, store_memory
from db.redis_client import (
    check_redis_health,
    clear_hot_memory,
    get_rate_limit_count,
    increment_rate_limit,
)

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


async def check_rate_limit(request: ChatRequest):
    count = await get_rate_limit_count(request.session_id)
    if count >= MAX_REQUESTS_PER_HOUR:
        raise HTTPException(status_code=429, detail=f"Rate limit: {MAX_REQUESTS_PER_HOUR} req/hour.")
    return request.session_id


@app.get("/health", response_model=HealthResponse)
async def health():
    services = {
        "api": "ok",
        "postgres": "unknown",
        "redis": await check_redis_health(),
        "qdrant": await check_qdrant_health(),
    }
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        services["postgres"] = "ok"
    except Exception as e:
        services["postgres"] = f"error: {str(e)[:40]}"
    return HealthResponse(status="ok", env=settings.app_env, services=services)


async def _store_semantic_memories(
    session_id: str, agent_key: str, user_text: str, assistant_text: str
):
    await store_memory(agent_key, session_id, f"User: {user_text}\nAssistant: {assistant_text}")


async def _persist_chat_results(db, session_id: str, clean_input: str, state: dict):
    primary_agent = state.get("current_agent", "research")
    step1_reply = state.get("step1_reply")
    step2_agent = state.get("step2_agent")
    step2_reply = state.get("step2_reply")

    await save_message(db, session_id, primary_agent, "user", clean_input)
    if step1_reply:
        await save_message(db, session_id, primary_agent, "assistant", step1_reply)
    if step2_agent and step2_reply and state.get("next_agent"):
        second_key = state["next_agent"]
        await save_message(db, session_id, second_key, "user", clean_input)
        await save_message(db, session_id, second_key, "assistant", step2_reply)

    for act in state.get("actions", []):
        await save_action_log(
            db,
            session_id=session_id,
            agent=act.get("agent", primary_agent),
            action=act.get("action", "respond"),
            detail=act.get("detail", ""),
            status=act.get("status", "success"),
        )

    for err in state.get("errors", []):
        await save_error_log(
            db,
            agent=err.get("agent", primary_agent),
            provider=err.get("provider", "groq"),
            error=err.get("error", ""),
            fallback=err.get("fallback", ""),
            resolved=err.get("resolved", False),
        )


@app.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    session_id: str = Depends(check_rate_limit),
    db=Depends(get_db),
):
    start = time.perf_counter()
    is_valid, clean, guard_msg = validate_user_input(request.message)
    if not is_valid:
        raise HTTPException(status_code=400, detail=guard_msg)

    await increment_rate_limit(session_id)

    try:
        state = await run_graph(clean, session_id=session_id, agent_mode=request.agent_mode)
    except Exception as e:
        logger.error(f"Graph error: {e}")
        async with AsyncSessionLocal() as err_db:
            await save_error_log(err_db, "orchestrator", "langgraph", str(e), fallback="", resolved=False)
            await err_db.commit()
        raise HTTPException(status_code=500, detail=str(e))

    primary_agent = state.get("current_agent", "research")
    step1_reply = state.get("step1_reply")
    step2_agent = state.get("step2_agent")
    step2_reply = state.get("step2_reply")
    final_reply = state.get("agent_output", "No response.")

    await _persist_chat_results(db, session_id, clean, state)

    background_tasks.add_task(
        _store_semantic_memories, session_id, primary_agent, clean, step1_reply or final_reply
    )
    if step2_agent and step2_reply and state.get("next_agent"):
        background_tasks.add_task(
            _store_semantic_memories, session_id, state["next_agent"], clean, step2_reply
        )

    return ChatResponse(
        reply=final_reply,
        agent_name=state.get("step1_agent") or primary_agent,
        provider=state.get("provider", "groq"),
        latency_ms=int((time.perf_counter() - start) * 1000),
        collaborated=bool(step2_agent),
        step1_agent=state.get("step1_agent"),
        step1_reply=step1_reply,
        step2_agent=step2_agent,
        step2_reply=step2_reply,
    )


@app.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    session_id: str = Depends(check_rate_limit),
):
    is_valid, clean, guard_msg = validate_user_input(request.message)
    if not is_valid:
        raise HTTPException(status_code=400, detail=guard_msg)

    await increment_rate_limit(session_id)

    async def event_generator():
        final_state = None
        try:
            async for event in stream_graph(clean, session_id=session_id, agent_mode=request.agent_mode):
                if event.get("type") == "done":
                    final_state = event.pop("state", None)
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as e:
            logger.error(f"Stream graph error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'detail': str(e)})}\n\n"
            return

        if final_state:
            try:
                async with AsyncSessionLocal() as stream_db:
                    await _persist_chat_results(stream_db, session_id, clean, final_state)
                    await stream_db.commit()
            except Exception as e:
                logger.warning(f"Stream DB persistence failed: {e}")

            try:
                primary_agent = final_state.get("current_agent", "research")
                step1_reply = final_state.get("step1_reply") or final_state.get("agent_output", "")
                await _store_semantic_memories(session_id, primary_agent, clean, step1_reply)
                if final_state.get("step2_agent") and final_state.get("step2_reply") and final_state.get("next_agent"):
                    await _store_semantic_memories(
                        session_id, final_state["next_agent"], clean, final_state["step2_reply"]
                    )
            except Exception as e:
                logger.warning(f"Stream Qdrant store failed: {e}")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/logs/actions")
async def get_action_logs(agent: str = None, limit: int = 50, db=Depends(get_db)):
    q = select(ActionLog).order_by(desc(ActionLog.created_at)).limit(limit)
    if agent and agent != "all":
        q = q.where(ActionLog.agent == agent)
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "agent": r.agent,
            "action": r.action,
            "detail": r.detail,
            "status": r.status,
            "timestamp": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


@app.get("/logs/errors")
async def get_error_logs(limit: int = 50, db=Depends(get_db)):
    rows = (await db.execute(select(ErrorLog).order_by(desc(ErrorLog.created_at)).limit(limit))).scalars().all()
    return [
        {
            "agent": r.agent,
            "provider": r.provider,
            "error": r.error,
            "fallback": r.fallback,
            "resolved": r.resolved,
            "timestamp": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


@app.delete("/memory/{session_id}")
async def clear_memory(session_id: str, db=Depends(get_db)):
    await clear_hot_memory(session_id)
    await clear_session_history(db, session_id)
    return {"message": f"Memory cleared for session {session_id}"}
