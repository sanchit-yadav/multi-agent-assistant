import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    status,
)
from fastapi import (
    Path as FastApiPath,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select

from core.auth import (
    AuthenticatedUser,
    can_use_real_google_tools,
    extract_client_ip,
    get_current_user,
    issue_demo_token,
)
from core.config import settings
from core.guardrails import redact_pii, validate_user_input
from core.logger import logger
from core.observability import shutdown_observability, trace_request
from core.orchestrator import GraphExecutionError, run_graph, stream_graph
from core.pydantic_schemas import (
    SESSION_ID_PATTERN,
    AuthMeResponse,
    CalendarCreateAction,
    ChatRequest,
    ChatResponse,
    DemoAuthResponse,
    EmailSendAction,
    HealthResponse,
    PendingActionOut,
)
from db.postgres import (
    AsyncSessionLocal,
    PendingAction,
    cancel_pending_action,
    check_postgres_health,
    claim_pending_action_for_execution,
    clear_session_history,
    clear_user_pending_actions,
    close_db,
    create_pending_action,
    finalize_pending_action,
    get_db,
    init_db,
    list_action_logs,
    list_error_logs,
    list_pending_actions,
    purge_expired_logs,
    save_action_log,
    save_error_log,
    save_message,
)
from db.qdrant_client import check_qdrant_health, close_qdrant, delete_user_vectors, store_memory
from db.redis_client import (
    check_redis_health,
    clear_hot_memory,
    close_redis,
    get_rate_limit_count,
    increment_rate_limit,
)
from tools.maps_tool import close_maps_session

MAX_REQUESTS_PER_HOUR = 50
_background_tasks: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Starting [{settings.app_env}]")
    settings.validate_runtime_security()
    await init_db()
    try:
        async with AsyncSessionLocal() as db:
            purged = await purge_expired_logs(db)
            await db.commit()
            if purged:
                logger.info(f"Purged {purged} expired log rows")
    except Exception as e:
        logger.warning(f"Log retention purge skipped: {e}")
    try:
        from db.qdrant_client import ensure_collection

        await ensure_collection()
    except Exception as e:
        logger.warning(f"Qdrant init skipped: {e}")
    yield
    if _background_tasks:
        await asyncio.gather(*_background_tasks, return_exceptions=True)
    shutdown_observability()
    await close_qdrant()
    await close_redis()
    await close_db()
    close_maps_session()
    logger.info("Shutting down")


app = FastAPI(title="Multi-Agent Assistant", version="2.0.0", lifespan=lifespan)

_allowed_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Auth-Token"],
)


def _to_pending_out(row: PendingAction) -> PendingActionOut:
    return PendingActionOut(
        id=row.id,
        session_id=row.session_id,
        agent=row.agent,
        action_type=row.action_type,
        preview=row.preview,
        status=row.status,
        result_text=row.result_text or "",
        created_at=row.created_at.isoformat() if row.created_at else "",
        expires_at=row.expires_at.isoformat() if row.expires_at else "",
    )


async def check_rate_limit(
    http_request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
):
    client_ip = extract_client_ip(http_request)
    user_bucket = f"user:{user.user_id}"
    ip_bucket = f"ip:{client_ip}"
    user_count, ip_count = await asyncio.gather(
        get_rate_limit_count(user_bucket),
        get_rate_limit_count(ip_bucket),
    )
    if user_count >= MAX_REQUESTS_PER_HOUR or ip_count >= MAX_REQUESTS_PER_HOUR:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit: {MAX_REQUESTS_PER_HOUR} req/hour.",
        )
    return user_bucket, ip_bucket


async def _collect_dependency_health() -> tuple[str, dict[str, str]]:
    pg_status, redis_status, qdrant_status = await asyncio.gather(
        check_postgres_health(),
        check_redis_health(),
        check_qdrant_health(),
    )
    services = {
        "api": "ok",
        "postgres": pg_status,
        "redis": redis_status,
        "qdrant": qdrant_status,
    }
    if pg_status != "ok":
        overall = "error"
    elif redis_status != "ok" or qdrant_status != "ok":
        overall = "degraded"
    else:
        overall = "ok"
    return overall, services


@app.get("/health/live")
async def health_live():
    return {"status": "ok", "env": settings.app_env}


@app.get("/health/ready", response_model=HealthResponse)
async def health_ready(strict: bool = False):
    overall, services = await _collect_dependency_health()
    body = HealthResponse(status=overall, env=settings.app_env, services=services)
    if overall == "error" or (strict and overall != "ok"):
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=body.model_dump())
    return body


@app.get("/health", response_model=HealthResponse)
async def health():
    overall, services = await _collect_dependency_health()
    return HealthResponse(status=overall, env=settings.app_env, services=services)


@app.post("/auth/demo", response_model=DemoAuthResponse)
async def auth_demo():
    if not settings.demo_mode or not settings.allow_public_demo:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public demo access is disabled.",
        )
    token, user_id = issue_demo_token()
    return DemoAuthResponse(token=token, user_id=user_id)


@app.get("/auth/me", response_model=AuthMeResponse)
async def auth_me(user: AuthenticatedUser = Depends(get_current_user)):
    return AuthMeResponse(user_id=user.user_id, is_owner=user.is_owner, is_demo=user.is_demo)


async def _store_semantic_memories(
    user_id: str, session_id: str, agent_key: str, user_text: str, assistant_text: str
):
    await store_memory(user_id, agent_key, session_id, f"User: {user_text}\nAssistant: {assistant_text}")


def _on_semantic_task_done(task: asyncio.Task):
    _background_tasks.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error(f"Background semantic memory write failed: {exc}")


def _schedule_semantic_memory(
    user_id: str, session_id: str, agent_key: str, user_text: str, assistant_text: str
) -> asyncio.Task:
    task = asyncio.create_task(_store_semantic_memories(user_id, session_id, agent_key, user_text, assistant_text))
    _background_tasks.add(task)
    task.add_done_callback(_on_semantic_task_done)
    return task


async def _persist_chat_results(
    db, user_id: str, session_id: str, clean_input: str, state: dict
) -> list[PendingActionOut]:
    primary_agent = state.get("current_agent", "research")
    step1_input = state.get("step1_input") or clean_input
    step1_reply = state.get("step1_reply")
    step2_agent = state.get("step2_agent")
    step2_input = state.get("step2_input")
    step2_reply = state.get("step2_reply")

    if primary_agent:
        await save_message(db, user_id, session_id, primary_agent, "user", step1_input)
        if step1_reply:
            await save_message(db, user_id, session_id, primary_agent, "assistant", step1_reply)
    if step2_agent and step2_reply and state.get("next_agent"):
        second_key = state["next_agent"]
        await save_message(db, user_id, session_id, second_key, "user", step2_input or clean_input)
        await save_message(db, user_id, session_id, second_key, "assistant", step2_reply)

    for act in state.get("actions", []):
        await save_action_log(
            db,
            user_id=user_id,
            session_id=session_id,
            agent=act.get("agent", primary_agent or "orchestrator"),
            action=act.get("action", "respond"),
            detail=act.get("detail", ""),
            status=act.get("status", "success"),
        )

    for err in state.get("errors", []):
        await save_error_log(
            db,
            user_id=user_id,
            agent=err.get("agent", primary_agent or "orchestrator"),
            provider=err.get("provider", "groq"),
            error=err.get("error", ""),
            fallback=err.get("fallback", ""),
            resolved=err.get("resolved", False),
        )

    pending_out: list[PendingActionOut] = []
    for p in state.get("pending_actions", []):
        action_id = uuid.uuid4().hex
        row = await create_pending_action(
            db=db,
            action_id=action_id,
            user_id=user_id,
            session_id=session_id,
            agent=p["agent"],
            action_type=p["action_type"],
            payload_json=json.dumps(p["payload"]),
            preview=p["preview"],
        )
        pending_out.append(_to_pending_out(row))
    return pending_out


@app.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    rate_buckets: tuple[str, str] = Depends(check_rate_limit),
    db=Depends(get_db),
):
    start = time.perf_counter()
    is_valid, clean, guard_msg = validate_user_input(request.message)
    if not is_valid:
        raise HTTPException(status_code=400, detail=guard_msg)

    user_bucket, ip_bucket = rate_buckets
    await asyncio.gather(increment_rate_limit(user_bucket), increment_rate_limit(ip_bucket))

    graph_kwargs: dict = {
        "session_id": request.session_id,
        "agent_mode": request.agent_mode,
        "user_id": user.user_id,
    }
    if request.timezone is not None:
        graph_kwargs["timezone"] = request.timezone

    with trace_request("api.chat", user.user_id, request.session_id, clean):
        try:
            state = await run_graph(
                clean,
                **graph_kwargs,
            )
        except GraphExecutionError as e:
            logger.error(f"Graph execution failed for user={user.user_id}: {e}")
            async with AsyncSessionLocal() as err_db:
                for err in e.errors or [{"agent": "orchestrator", "provider": "langgraph", "error": str(e), "fallback": "", "resolved": False}]:
                    await save_error_log(
                        err_db,
                        user.user_id,
                        err.get("agent", "orchestrator"),
                        err.get("provider", "langgraph"),
                        redact_pii(err.get("error", str(e))),
                        fallback=err.get("fallback", ""),
                        resolved=err.get("resolved", False),
                    )
                await err_db.commit()
            raise HTTPException(status_code=500, detail="Internal error while processing your request.")
        except Exception as e:
            logger.error(f"Graph error for user={user.user_id}: {e}")
            async with AsyncSessionLocal() as err_db:
                await save_error_log(
                    err_db, user.user_id, "orchestrator", "langgraph", redact_pii(str(e)), fallback="", resolved=False
                )
                await err_db.commit()
            raise HTTPException(status_code=500, detail="Internal error while processing your request.")

    primary_agent = state.get("current_agent", "research")
    step1_reply = state.get("step1_reply")
    step2_agent = state.get("step2_agent")
    step2_reply = state.get("step2_reply")
    final_reply = state.get("agent_output", "No response.")

    pending_out = await _persist_chat_results(db, user.user_id, request.session_id, clean, state)

    if primary_agent and not state.get("error"):
        _schedule_semantic_memory(
            user.user_id, request.session_id, primary_agent, clean, step1_reply or final_reply
        )
    if step2_agent and step2_reply and state.get("next_agent"):
        _schedule_semantic_memory(
            user.user_id, request.session_id, state["next_agent"], clean, step2_reply
        )

    return ChatResponse(
        reply=final_reply,
        agent_name=state.get("step1_agent") or primary_agent or "orchestrator",
        provider=state.get("provider", "groq"),
        latency_ms=int((time.perf_counter() - start) * 1000),
        collaborated=bool(step2_agent),
        step1_agent=state.get("step1_agent"),
        step1_reply=step1_reply,
        step2_agent=step2_agent,
        step2_reply=step2_reply,
        pending_actions=pending_out,
    )


@app.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    http_request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    rate_buckets: tuple[str, str] = Depends(check_rate_limit),
):
    is_valid, clean, guard_msg = validate_user_input(request.message)
    if not is_valid:
        raise HTTPException(status_code=400, detail=guard_msg)

    user_bucket, ip_bucket = rate_buckets
    await asyncio.gather(increment_rate_limit(user_bucket), increment_rate_limit(ip_bucket))

    async def event_generator():
        final_state = None
        done_event = None
        stream_kwargs: dict = {
            "session_id": request.session_id,
            "agent_mode": request.agent_mode,
            "user_id": user.user_id,
        }
        if request.timezone is not None:
            stream_kwargs["timezone"] = request.timezone

        with trace_request("api.chat_stream", user.user_id, request.session_id, clean):
            try:
                async for event in stream_graph(
                    clean,
                    **stream_kwargs,
                ):
                    if await http_request.is_disconnected():
                        logger.info(f"Client disconnected during SSE stream (user={user.user_id})")
                        return
                    if event.get("type") == "error":
                        async with AsyncSessionLocal() as err_db:
                            for err in event.get("errors") or [
                                {"agent": "orchestrator", "provider": "langgraph", "error": event.get("detail", ""), "fallback": "", "resolved": False}
                            ]:
                                await save_error_log(
                                    err_db,
                                    user.user_id,
                                    err.get("agent", "orchestrator"),
                                    err.get("provider", "langgraph"),
                                    redact_pii(err.get("error", "")),
                                    fallback=err.get("fallback", ""),
                                    resolved=err.get("resolved", False),
                                )
                            await err_db.commit()
                        yield f"data: {json.dumps({'type': 'error', 'detail': event.get('detail', 'Request processing failed.')})}\n\n"
                        return
                    if event.get("type") == "done":
                        final_state = event.pop("state", None)
                        done_event = event
                        break
                    yield f"data: {json.dumps(event)}\n\n"
            except asyncio.CancelledError:
                logger.info(f"SSE stream cancelled (user={user.user_id})")
                return
            except Exception as e:
                logger.error(f"Stream graph error for user={user.user_id}: {e}")
                yield f"data: {json.dumps({'type': 'error', 'detail': 'Internal error while streaming response.'})}\n\n"
                return

        pending_out: list[PendingActionOut] = []
        if final_state:
            try:
                async with AsyncSessionLocal() as stream_db:
                    pending_out = await _persist_chat_results(
                        stream_db, user.user_id, request.session_id, clean, final_state
                    )
                    await stream_db.commit()
            except Exception as e:
                logger.warning(f"Stream DB persistence failed: {e}")

            for p in pending_out:
                yield f"data: {json.dumps({'type': 'pending_action', 'pending_action': p.model_dump()})}\n\n"

            primary_agent = final_state.get("current_agent", "research")
            if primary_agent and not final_state.get("error"):
                step1_reply = final_state.get("step1_reply") or final_state.get("agent_output", "")
                _schedule_semantic_memory(user.user_id, request.session_id, primary_agent, clean, step1_reply)
            if final_state.get("step2_agent") and final_state.get("step2_reply") and final_state.get("next_agent"):
                _schedule_semantic_memory(
                    user.user_id, request.session_id, final_state["next_agent"], clean, final_state["step2_reply"]
                )

        if done_event:
            done_event["pending_actions"] = [p.model_dump() for p in pending_out]
            yield f"data: {json.dumps(done_event)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/approvals", response_model=list[PendingActionOut])
async def get_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    rows = await list_pending_actions(db, user.user_id, status_filter=status_filter, limit=limit, offset=offset)
    return [_to_pending_out(r) for r in rows]


@app.post("/approvals/{action_id}/approve", response_model=PendingActionOut)
async def approve_action(
    action_id: str = FastApiPath(..., pattern=r"^[A-Za-z0-9_-]{1,64}$"),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    row, err_code = await claim_pending_action_for_execution(db, action_id, user.user_id)
    if err_code == "not_found":
        raise HTTPException(status_code=404, detail="Pending action not found.")
    if err_code == "expired":
        raise HTTPException(status_code=410, detail="Pending action has expired.")
    if err_code == "conflict" or row is None:
        raise HTTPException(status_code=409, detail="Pending action has already been resolved.")

    payload = json.loads(row.payload_json)
    is_simulated = settings.demo_mode or user.is_demo

    if not is_simulated and not can_use_real_google_tools(user):
        await finalize_pending_action(db, row.id, user.user_id, "failed", "Owner authorization required.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the configured owner may execute real Gmail or Calendar actions.",
        )

    try:
        if row.action_type == "send_email":
            validated = EmailSendAction(**payload)
            if is_simulated:
                result_text = f"[DEMO] Approved simulated email to {validated.to} (Subject: '{validated.subject}')."
                action_name = "demo_send_email_approved"
            else:
                from tools.gmail_tool import send_email

                result_text = await asyncio.to_thread(send_email, str(validated.to), validated.subject, validated.body)
                action_name = "send_email_executed"
        elif row.action_type == "create_event":
            validated = CalendarCreateAction(**payload)
            if is_simulated:
                result_text = f"[DEMO] Approved simulated event '{validated.title}' on {validated.date} at {validated.time}."
                action_name = "demo_create_event_approved"
            else:
                from tools.calendar_tool import create_event

                result_text = await asyncio.to_thread(
                    create_event,
                    validated.title,
                    validated.date,
                    validated.time,
                    validated.duration_hours,
                    validated.description,
                )
                action_name = "create_event_executed"
        else:
            await finalize_pending_action(db, row.id, user.user_id, "failed", "Unsupported action type.")
            raise HTTPException(status_code=400, detail="Unsupported action type.")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Approved action {row.id} failed for user={user.user_id}: {e}")
        await finalize_pending_action(db, row.id, user.user_id, "failed", "Execution failed.")
        async with AsyncSessionLocal() as log_db:
            await save_action_log(
                log_db, user.user_id, row.session_id, row.agent, f"{row.action_type}_failed", str(e), status="error"
            )
            await log_db.commit()
        raise HTTPException(status_code=502, detail="External tool execution failed.")

    await finalize_pending_action(db, row.id, user.user_id, "executed", result_text)
    async with AsyncSessionLocal() as log_db:
        await save_action_log(log_db, user.user_id, row.session_id, row.agent, action_name, "Approved and executed")
        await log_db.commit()

    refreshed = (
        await db.execute(
            select(PendingAction).where(PendingAction.id == row.id, PendingAction.user_id == user.user_id)
        )
    ).scalar_one()
    return _to_pending_out(refreshed)


@app.post("/approvals/{action_id}/cancel", response_model=PendingActionOut)
async def cancel_action(
    action_id: str = FastApiPath(..., pattern=r"^[A-Za-z0-9_-]{1,64}$"),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    row, err_code = await cancel_pending_action(db, action_id, user.user_id)
    if err_code == "not_found":
        raise HTTPException(status_code=404, detail="Pending action not found.")
    if err_code == "conflict" or row is None:
        raise HTTPException(status_code=409, detail="Pending action has already been resolved.")
    return _to_pending_out(row)


@app.get("/logs/actions")
async def get_action_logs(
    agent: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    rows = await list_action_logs(db, user.user_id, agent=agent, limit=limit, offset=offset)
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
async def get_error_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    rows = await list_error_logs(db, user.user_id, limit=limit, offset=offset)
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
async def clear_memory(
    session_id: str = FastApiPath(..., pattern=SESSION_ID_PATTERN),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    deleted: dict[str, int | bool] = {}
    errors: dict[str, str] = {}

    try:
        deleted["db_history"] = await clear_session_history(db, user.user_id, session_id)
    except Exception as e:
        errors["db_history"] = str(e)

    try:
        deleted["db_pending_actions"] = await clear_user_pending_actions(db, user.user_id, session_id)
    except Exception as e:
        errors["db_pending_actions"] = str(e)

    try:
        deleted["redis_keys"] = await clear_hot_memory(user.user_id, session_id)
    except Exception as e:
        errors["redis"] = str(e)

    qdrant_ok, qdrant_err = await delete_user_vectors(user.user_id, session_id=session_id)
    deleted["qdrant_vectors"] = qdrant_ok
    if not qdrant_ok and qdrant_err:
        errors["qdrant"] = qdrant_err

    return {
        "message": f"Memory cleared for session {session_id}" if not errors else f"Memory partially cleared for session {session_id}",
        "partial_failure": bool(errors),
        "deleted": deleted,
        "errors": errors,
    }
