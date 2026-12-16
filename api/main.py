import asyncio
import json
import re
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
    Response,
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
    can_use_real_google_tools,  # noqa: F401
    delete_supabase_auth_user,
    extract_client_ip,
    get_current_user,
    issue_demo_token,
)
from core.captcha import verify_turnstile_token
from core.config import settings
from core.guardrails import redact_pii, validate_user_input
from core.logger import logger
from core.observability import setup_error_tracking, shutdown_observability, trace_request, update_trace_span
from core.orchestrator import GraphExecutionError, run_graph, stream_graph
from core.pydantic_schemas import (
    SESSION_ID_PATTERN,
    AccountDeleteResponse,
    AccountExportResponse,
    AgentMetaOut,
    AuthMeResponse,
    CalendarCreateAction,
    ChatRequest,
    ChatResponse,
    DemoAuthResponse,
    EmailSendAction,
    FeaturesMetaOut,
    HealthResponse,
    LimitsMetaOut,
    LinksMetaOut,
    MetaResponse,
    MetricsSummaryResponse,
    ModelsMetaOut,
    PendingActionOut,
    SessionListResponse,
    SessionMemoryResponse,
    SessionRenameRequest,
    SessionSummaryOut,
)
from core.request_context import get_request_id, reset_request_context, set_request_context
from core.retention import retention_worker, run_retention_cleanup
from core.security import (
    acquire_stream_slot,
    anonymize_client_ip,
    can_use_real_google_tools_effective,
    check_spending_caps,
    get_effective_runtime_flags,
    get_spending_status,
    hash_request_payload,
    record_spending,
    release_stream_slot,
    validate_live_email_recipient,
)
from db.postgres import (
    AsyncSessionLocal,
    PendingAction,
    acquire_idempotency_key,
    cancel_pending_action,
    check_postgres_health,
    claim_pending_action_for_execution,
    clear_session_history,
    clear_user_pending_actions,
    close_db,
    complete_idempotency_key,
    create_pending_action,
    delete_all_user_data,
    delete_chat_session,
    export_user_data,
    finalize_pending_action,
    get_db,
    get_metrics_summary,
    init_db,
    list_action_logs,
    list_error_logs,
    list_pending_actions,
    list_session_messages,
    list_user_sessions,
    purge_expired_logs,  # noqa: F401
    release_idempotency_key,
    rename_chat_session,
    save_action_log,
    save_error_log,
    save_message,
    save_usage_event,
    upsert_chat_session,
)
from db.qdrant_client import check_qdrant_health, close_qdrant, delete_user_vectors, store_memory
from db.redis_client import (
    check_redis_health,
    clear_hot_memory,
    close_redis,
    get_rate_limit_count,
    increment_rate_limit,
    require_shared_redis_in_production,
)
from tools.maps_tool import close_async_maps_session, close_maps_session

MAX_REQUESTS_PER_HOUR = settings.rate_limit.max_requests_per_hour
_background_tasks: set[asyncio.Task] = set()


def _bounded_limit(limit: int | None) -> int:
    default_lim = settings.rate_limit.pagination_default_limit
    max_lim = settings.rate_limit.pagination_max_limit
    if limit is None:
        return default_lim
    if limit < 1 or limit > max_lim:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"limit must be between 1 and {max_lim}.",
        )
    return limit


def _validate_action_id(action_id: str) -> str:
    if not re.fullmatch(settings.auth.action_id_pattern, action_id):
        raise HTTPException(status_code=422, detail="Invalid action_id format.")
    return action_id


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Starting [{settings.app_env}]")
    settings.validate_runtime_security()
    setup_error_tracking()
    await require_shared_redis_in_production()
    await init_db()
    try:
        purge_stats = await run_retention_cleanup()
        if any(purge_stats.values()):
            logger.info(f"Initial retention cleanup: {purge_stats}")
    except Exception as e:
        logger.warning(f"Retention cleanup skipped: {e}")
    try:
        from db.qdrant_client import ensure_collection

        await ensure_collection()
    except Exception as e:
        logger.warning(f"Qdrant init skipped: {e}")

    stop_retention = asyncio.Event()
    retention_task = asyncio.create_task(retention_worker(stop_retention))
    yield
    stop_retention.set()
    retention_task.cancel()
    try:
        await retention_task
    except asyncio.CancelledError:
        pass
    if _background_tasks:
        await asyncio.gather(*_background_tasks, return_exceptions=True)
    shutdown_observability()
    await close_qdrant()
    await close_redis()
    await close_db()
    await close_async_maps_session()
    close_maps_session()
    logger.info("Shutting down")


app = FastAPI(
    title=settings.app_name,
    description=settings.app_description,
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors.origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Auth-Token",
        "Idempotency-Key",
        "X-Turnstile-Token",
        settings.observability.request_id_header,
    ],
    expose_headers=[settings.observability.request_id_header, "Idempotency-Replayed"],
)

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    header_name = settings.observability.request_id_header
    raw_id = (request.headers.get(header_name) or "").strip()
    max_len = settings.observability.request_id_max_len
    if raw_id and len(raw_id) <= max_len and _SAFE_REQUEST_ID_RE.fullmatch(raw_id):
        req_id = raw_id
    else:
        req_id = uuid.uuid4().hex
    tokens = set_request_context(request_id=req_id)
    try:
        response = await call_next(request)
    finally:
        reset_request_context(tokens)
    response.headers[header_name] = req_id
    return response


def _to_pending_out(row: PendingAction) -> PendingActionOut:
    return PendingActionOut(
        id=row.id,
        session_id=row.session_id,
        agent=row.agent,
        action_type=row.action_type,
        preview=row.preview,
        status=row.status,
        result_text=row.result_text or "",
        request_id=getattr(row, "request_id", "-") or "-",
        client_ip=getattr(row, "client_ip", "") or "",
        created_at=row.created_at.isoformat() if row.created_at else "",
        expires_at=row.expires_at.isoformat() if row.expires_at else "",
    )


def _parse_idempotency_key(http_request: Request) -> str | None:
    raw = (http_request.headers.get("Idempotency-Key") or "").strip()
    if not raw:
        return None
    if not re.fullmatch(settings.auth.idempotency_key_pattern, raw):
        raise HTTPException(status_code=422, detail="Invalid Idempotency-Key header format.")
    return raw


def _enforce_maintenance_writable(flags: dict[str, bool]) -> None:
    if flags.get("maintenance_read_only"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service is temporarily in read-only maintenance mode.",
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
    cap = settings.rate_limit.max_requests_per_hour
    if user_count >= cap or ip_count >= cap:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit: {cap} req/hour.",
        )
    return user_bucket, ip_bucket


@app.get("/meta", response_model=MetaResponse)
async def get_meta(response: Response):
    app_cfg = settings.app
    rl_cfg = settings.rate_limit
    auth_cfg = settings.auth
    flags = await get_effective_runtime_flags()
    response.headers["Cache-Control"] = f"public, max-age={app_cfg.meta_cache_ttl_seconds}"
    agents = [
        AgentMetaOut(
            key=a["key"],
            label=a["label"],
            icon=a.get("icon", ""),
            description=a.get("description", ""),
        )
        for a in app_cfg.agents
    ]
    return MetaResponse(
        app_name=app_cfg.name,
        app_description=app_cfg.description,
        app_version=app_cfg.version,
        app_tagline=app_cfg.tagline,
        agents=agents,
        modes=[a.key for a in agents],
        timezones=app_cfg.timezones,
        default_timezone=app_cfg.default_timezone,
        models=ModelsMetaOut(
            groq_model=settings.groq_model,
            gemini_model=settings.gemini_model,
            gemini_embedding_model=settings.gemini_embedding_model,
        ),
        limits=LimitsMetaOut(
            max_message_length=settings.guardrails.max_message_length,
            ui_max_messages=app_cfg.ui_max_messages,
            rate_limit_max_per_hour=rl_cfg.max_requests_per_hour,
            rate_limit_window_seconds=rl_cfg.window_seconds,
            pagination_default_limit=rl_cfg.pagination_default_limit,
            pagination_max_limit=rl_cfg.pagination_max_limit,
            pending_action_ttl_minutes=settings.pending_action_ttl_minutes,
            max_concurrent_streams_per_user=rl_cfg.max_concurrent_streams_per_user,
            daily_app_llm_calls_limit=rl_cfg.daily_app_llm_calls_limit,
            daily_user_llm_calls_limit=rl_cfg.daily_user_llm_calls_limit,
            daily_app_tokens_limit=rl_cfg.daily_app_tokens_limit,
            daily_user_tokens_limit=rl_cfg.daily_user_tokens_limit,
            daily_app_searches_limit=rl_cfg.daily_app_searches_limit,
            daily_user_searches_limit=rl_cfg.daily_user_searches_limit,
            daily_app_embeddings_limit=rl_cfg.daily_app_embeddings_limit,
            daily_user_embeddings_limit=rl_cfg.daily_user_embeddings_limit,
        ),
        features=FeaturesMetaOut(
            demo_mode=flags["demo_mode"],
            guest_demo_enabled=bool(flags["demo_mode"] and flags["allow_public_demo"]),
            live_tools_enabled=flags["live_tools_enabled"],
            maintenance_read_only=flags["maintenance_read_only"],
            captcha_enabled=auth_cfg.captcha_enabled,
            turnstile_site_key=auth_cfg.turnstile_site_key if auth_cfg.captcha_enabled else "",
        ),
        links=LinksMetaOut(
            github_url=app_cfg.github_url,
            linkedin_url=app_cfg.linkedin_url,
            contact_url=app_cfg.contact_url,
        ),
    )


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
async def auth_demo(http_request: Request):
    flags = await get_effective_runtime_flags()
    if not flags["demo_mode"] or not flags["allow_public_demo"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public demo access is disabled.",
        )
    client_ip = extract_client_ip(http_request)
    if settings.auth.captcha_enabled:
        ok_cap, cap_err = await verify_turnstile_token(
            http_request.headers.get("X-Turnstile-Token"), remote_ip=client_ip
        )
        if not ok_cap:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=cap_err)
    guest_bucket = f"guest_create_ip:{client_ip}"
    count = await get_rate_limit_count(guest_bucket)
    cap = settings.rate_limit.guest_demo_max_per_hour
    if count >= cap:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Guest session rate limit reached ({cap}/hour).",
        )
    await increment_rate_limit(guest_bucket)
    token, user_id = issue_demo_token()
    return DemoAuthResponse(token=token, user_id=user_id)


@app.get("/auth/me", response_model=AuthMeResponse)
async def auth_me(user: AuthenticatedUser = Depends(get_current_user)):
    return AuthMeResponse(
        user_id=user.user_id,
        is_owner=user.is_owner,
        is_demo=user.is_demo,
        auth_method=user.auth_method,
    )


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
    db, user_id: str, session_id: str, clean_input: str, state: dict, client_ip: str = ""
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

    await upsert_chat_session(db, user_id, session_id, title_candidate=clean_input)

    req_id = get_request_id()
    safe_ip = anonymize_client_ip(client_ip)
    for t in state.get("telemetry", []):
        model_id = t.get("model") or settings.groq_model
        in_tok = int(t.get("input_tokens", 0))
        out_tok = int(t.get("output_tokens", 0))
        tot_tok = int(t.get("total_tokens", in_tok + out_tok))
        cost_usd = t.get("cost_usd")
        if cost_usd is None:
            cost_usd = round(
                settings.pricing.estimate_cost_usd(model_id, in_tok, out_tok),
                settings.observability.telemetry_cost_precision,
            )
        await save_usage_event(
            db,
            user_id=user_id,
            session_id=session_id,
            request_id=req_id,
            agent=t.get("agent", primary_agent or "orchestrator"),
            provider=t.get("provider", state.get("provider", "groq")),
            model=model_id,
            latency_ms=int(t.get("latency_ms", 0)),
            fallback_used=bool(t.get("fallback_used", False)),
            success=bool(t.get("success", True)),
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=tot_tok,
            tokens_estimated=bool(t.get("tokens_estimated", True)),
            cost_usd=float(cost_usd),
        )

    for act in state.get("actions", []):
        await save_action_log(
            db,
            user_id=user_id,
            session_id=session_id,
            agent=act.get("agent", primary_agent or "orchestrator"),
            action=act.get("action", "respond"),
            detail=act.get("detail", ""),
            status=act.get("status", "success"),
            request_id=req_id,
            client_ip=safe_ip,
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
            request_id=req_id,
            client_ip=safe_ip,
        )
        pending_out.append(_to_pending_out(row))
    return pending_out


async def _record_chat_spending(user_id: str, clean: str, final_reply: str, state: dict) -> None:
    telemetry = state.get("telemetry", [])
    llm_calls = max(1, len(telemetry))
    tokens = sum(int(t.get("total_tokens", 0)) for t in telemetry)
    if tokens <= 0:
        divisor = settings.llm.approx_chars_per_token
        tokens = max(1, (len(clean) + len(final_reply)) // divisor)
    searches = sum(1 for a in state.get("actions", []) if a.get("action") == "web_search")
    embeddings = 1 + (1 if state.get("current_agent") and not state.get("error") else 0) + (
        1 if state.get("step2_agent") and state.get("step2_reply") else 0
    )
    await record_spending(
        user_id,
        llm_calls=llm_calls,
        tokens=tokens,
        searches=searches,
        embeddings=embeddings,
    )


@app.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    http_request: Request,
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
    rate_buckets: tuple[str, str] = Depends(check_rate_limit),
    db=Depends(get_db),
):
    flags = await get_effective_runtime_flags()
    _enforce_maintenance_writable(flags)

    idem_key = _parse_idempotency_key(http_request)
    idem_rec_id: int | None = None
    if idem_key:
        req_hash = hash_request_payload("/chat", request.model_dump())
        idem_status, idem_row = await acquire_idempotency_key(user.user_id, "/chat", idem_key, req_hash)
        if idem_status == "conflict":
            raise HTTPException(status_code=409, detail="Idempotency-Key reused with different request payload.")
        if idem_status == "in_progress":
            raise HTTPException(status_code=409, detail="Request with this Idempotency-Key is currently in progress.")
        if idem_status == "replay" and idem_row is not None:
            response.headers["Idempotency-Replayed"] = "true"
            return ChatResponse(**json.loads(idem_row.response_json))
        idem_rec_id = idem_row.id if idem_row else None

    try:
        start = time.perf_counter()
        is_valid, clean, guard_msg = validate_user_input(request.message)
        if not is_valid:
            raise HTTPException(status_code=400, detail=guard_msg)

        await check_spending_caps(user.user_id, metrics=("llm_calls", "tokens", "searches", "embeddings"))

        user_bucket, ip_bucket = rate_buckets
        await asyncio.gather(increment_rate_limit(user_bucket), increment_rate_limit(ip_bucket))

        graph_kwargs: dict = {
            "session_id": request.session_id,
            "agent_mode": request.agent_mode,
            "user_id": user.user_id,
        }
        if request.timezone is not None:
            graph_kwargs["timezone"] = request.timezone

        with trace_request("api.chat", user.user_id, request.session_id, clean) as trace_span:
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
            update_trace_span(
                trace_span,
                output=state.get("agent_output", ""),
                metadata={
                    "agent": state.get("current_agent", ""),
                    "provider": state.get("provider", ""),
                    "collaborated": bool(state.get("collaborate", False)),
                },
            )

        primary_agent = state.get("current_agent", "research")
        step1_reply = state.get("step1_reply")
        step2_agent = state.get("step2_agent")
        step2_reply = state.get("step2_reply")
        final_reply = state.get("agent_output", "No response.")

        pending_out = await _persist_chat_results(
            db, user.user_id, request.session_id, clean, state, client_ip=extract_client_ip(http_request)
        )
        await db.commit()
        await _record_chat_spending(user.user_id, clean, final_reply, state)

        if primary_agent and not state.get("error"):
            _schedule_semantic_memory(
                user.user_id, request.session_id, primary_agent, clean, step1_reply or final_reply
            )
        if step2_agent and step2_reply and state.get("next_agent"):
            _schedule_semantic_memory(
                user.user_id, request.session_id, state["next_agent"], clean, step2_reply
            )

        resp_model = ChatResponse(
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
        if idem_rec_id is not None:
            await complete_idempotency_key(idem_rec_id, 200, resp_model.model_dump_json())
        return resp_model
    except Exception:
        await db.rollback()
        if idem_rec_id is not None:
            await release_idempotency_key(idem_rec_id)
        raise


@app.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    http_request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    rate_buckets: tuple[str, str] = Depends(check_rate_limit),
):
    flags = await get_effective_runtime_flags()
    _enforce_maintenance_writable(flags)

    idem_key = _parse_idempotency_key(http_request)
    idem_rec_id: int | None = None
    if idem_key:
        req_hash = hash_request_payload("/chat/stream", request.model_dump())
        idem_status, idem_row = await acquire_idempotency_key(user.user_id, "/chat/stream", idem_key, req_hash)
        if idem_status == "conflict":
            raise HTTPException(status_code=409, detail="Idempotency-Key reused with different request payload.")
        if idem_status == "in_progress":
            raise HTTPException(status_code=409, detail="Stream request with this Idempotency-Key is currently in progress.")
        if idem_status == "replay" and idem_row is not None:
            cached_frames = json.loads(idem_row.response_json)

            async def _replay_sse():
                for frame in cached_frames:
                    yield frame

            return StreamingResponse(
                _replay_sse(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Idempotency-Replayed": "true"},
            )
        idem_rec_id = idem_row.id if idem_row else None

    try:
        is_valid, clean, guard_msg = validate_user_input(request.message)
        if not is_valid:
            raise HTTPException(status_code=400, detail=guard_msg)

        await check_spending_caps(user.user_id, metrics=("llm_calls", "tokens", "searches", "embeddings"))
        stream_bucket = await acquire_stream_slot(user.user_id)
    except Exception:
        if idem_rec_id is not None:
            await release_idempotency_key(idem_rec_id)
        raise

    user_bucket, ip_bucket = rate_buckets
    await asyncio.gather(increment_rate_limit(user_bucket), increment_rate_limit(ip_bucket))
    client_ip = extract_client_ip(http_request)

    async def event_generator():
        final_state = None
        done_event = None
        recorded_frames: list[str] = []
        stream_completed = False
        stream_kwargs: dict = {
            "session_id": request.session_id,
            "agent_mode": request.agent_mode,
            "user_id": user.user_id,
        }
        if request.timezone is not None:
            stream_kwargs["timezone"] = request.timezone

        try:
            with trace_request("api.chat_stream", user.user_id, request.session_id, clean) as trace_span:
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
                            update_trace_span(trace_span, error=event.get("detail", "Request processing failed."))
                            yield f"data: {json.dumps({'type': 'error', 'detail': event.get('detail', 'Request processing failed.')})}\n\n"
                            return
                        if event.get("type") == "done":
                            final_state = event.pop("state", None)
                            done_event = event
                            update_trace_span(
                                trace_span,
                                output=(final_state or {}).get("agent_output", ""),
                                metadata={
                                    "agent": (final_state or {}).get("current_agent", ""),
                                    "provider": event.get("provider", ""),
                                    "collaborated": bool(event.get("collaborated", False)),
                                },
                            )
                            break
                        frame = f"data: {json.dumps(event)}\n\n"
                        if idem_rec_id is not None:
                            recorded_frames.append(frame)
                        yield frame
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
                            stream_db, user.user_id, request.session_id, clean, final_state, client_ip=client_ip
                        )
                        await stream_db.commit()
                except Exception as e:
                    logger.warning(f"Stream DB persistence failed: {e}")

                await _record_chat_spending(
                    user.user_id, clean, final_state.get("agent_output", ""), final_state
                )

                for p in pending_out:
                    frame = f"data: {json.dumps({'type': 'pending_action', 'pending_action': p.model_dump()})}\n\n"
                    if idem_rec_id is not None:
                        recorded_frames.append(frame)
                    yield frame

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
                frame = f"data: {json.dumps(done_event)}\n\n"
                if idem_rec_id is not None:
                    recorded_frames.append(frame)
                yield frame
                stream_completed = True
        finally:
            await release_stream_slot(stream_bucket)
            if idem_rec_id is not None:
                if stream_completed:
                    await complete_idempotency_key(idem_rec_id, 200, json.dumps(recorded_frames))
                else:
                    await release_idempotency_key(idem_rec_id)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/approvals", response_model=list[PendingActionOut])
async def get_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    lim = _bounded_limit(limit)
    rows = await list_pending_actions(db, user.user_id, status_filter=status_filter, limit=lim, offset=offset)
    return [_to_pending_out(r) for r in rows]


@app.post("/approvals/{action_id}/approve", response_model=PendingActionOut)
async def approve_action(
    action_id: str,
    http_request: Request,
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    _validate_action_id(action_id)
    flags = await get_effective_runtime_flags()
    _enforce_maintenance_writable(flags)

    idem_key = _parse_idempotency_key(http_request)
    idem_record_id: int | None = None
    if idem_key is not None:
        req_hash = hash_request_payload(f"POST:/approvals/{action_id}/approve", {"action_id": action_id})
        idem_state, cached_rec = await acquire_idempotency_key(
            user.user_id,
            f"POST:/approvals/{action_id}/approve",
            idem_key,
            req_hash,
        )
        if idem_state == "replay" and cached_rec is not None:
            response.headers["Idempotency-Replayed"] = "true"
            return PendingActionOut(**json.loads(cached_rec.response_json or "{}"))
        if idem_state == "conflict":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key was already used for a different approval request.",
            )
        if idem_state == "in_progress":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A matching approval request is already in progress.",
            )
        if cached_rec is not None:
            idem_record_id = cached_rec.id

    req_id = get_request_id()
    anon_ip = anonymize_client_ip(extract_client_ip(http_request))

    try:
        row, err_code = await claim_pending_action_for_execution(db, action_id, user.user_id)
        if err_code == "not_found":
            raise HTTPException(status_code=404, detail="Pending action not found.")
        if err_code == "expired":
            raise HTTPException(status_code=410, detail="Pending action has expired.")
        if err_code == "conflict" or row is None:
            raise HTTPException(status_code=409, detail="Pending action has already been resolved.")

        payload = json.loads(row.payload_json)
        is_simulated = flags["demo_mode"] or user.is_demo or (not flags["live_tools_enabled"])

        if not is_simulated and not can_use_real_google_tools_effective(
            user,
            live_tools_override=flags["live_tools_enabled"],
            demo_mode_override=flags["demo_mode"],
        ):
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
                    allowed, domain_reason = validate_live_email_recipient(str(validated.to))
                    if not allowed:
                        await finalize_pending_action(db, row.id, user.user_id, "failed", domain_reason)
                        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=domain_reason)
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
            await save_action_log(
                db,
                user.user_id,
                row.session_id,
                row.agent,
                f"{row.action_type}_failed",
                str(e),
                status="error",
                request_id=req_id,
                client_ip=anon_ip,
            )
            await db.commit()
            raise HTTPException(status_code=502, detail="External tool execution failed.")

        await finalize_pending_action(db, row.id, user.user_id, "executed", result_text)
        await save_action_log(
            db,
            user.user_id,
            row.session_id,
            row.agent,
            action_name,
            "Approved and executed",
            request_id=req_id,
            client_ip=anon_ip,
        )

        refreshed = (
            await db.execute(
                select(PendingAction).where(PendingAction.id == row.id, PendingAction.user_id == user.user_id)
            )
        ).scalar_one()
        out = _to_pending_out(refreshed)
        await db.commit()
        if idem_record_id is not None:
            await complete_idempotency_key(idem_record_id, 200, out.model_dump_json())
        return out
    except BaseException:
        await db.rollback()
        if idem_record_id is not None:
            await release_idempotency_key(idem_record_id)
        raise


@app.post("/approvals/{action_id}/cancel", response_model=PendingActionOut)
async def cancel_action(
    action_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    _validate_action_id(action_id)
    _enforce_maintenance_writable(await get_effective_runtime_flags())
    row, err_code = await cancel_pending_action(db, action_id, user.user_id)
    if err_code == "not_found":
        raise HTTPException(status_code=404, detail="Pending action not found.")
    if err_code == "conflict" or row is None:
        raise HTTPException(status_code=409, detail="Pending action has already been resolved.")
    return _to_pending_out(row)


@app.get("/logs/actions")
async def get_action_logs(
    agent: str | None = None,
    limit: int | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    lim = _bounded_limit(limit)
    rows = await list_action_logs(db, user.user_id, agent=agent, limit=lim, offset=offset)
    return [
        {
            "agent": r.agent,
            "action": r.action,
            "detail": r.detail,
            "status": r.status,
            "request_id": r.request_id,
            "client_ip": r.client_ip,
            "timestamp": r.created_at.isoformat() if r.created_at else "",
        }
        for r in rows
    ]


@app.get("/usage/caps")
async def get_usage_caps(user: AuthenticatedUser = Depends(get_current_user)):
    return await get_spending_status(user.user_id)


@app.get("/logs/errors")
async def get_error_logs(
    limit: int | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    lim = _bounded_limit(limit)
    rows = await list_error_logs(db, user.user_id, limit=lim, offset=offset)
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


@app.get("/sessions", response_model=SessionListResponse)
async def list_sessions(
    limit: int | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    lim = _bounded_limit(limit)
    items, total = await list_user_sessions(db, user.user_id, limit=lim, offset=offset)
    return SessionListResponse(
        sessions=[SessionSummaryOut(**item) for item in items],
        total=total,
        limit=lim,
        offset=offset,
        has_more=(offset + len(items)) < total,
    )


@app.patch("/sessions/{session_id}", response_model=SessionSummaryOut)
async def patch_session_title(
    body: SessionRenameRequest,
    session_id: str = FastApiPath(..., pattern=SESSION_ID_PATTERN),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    _enforce_maintenance_writable(await get_effective_runtime_flags())
    updated = await rename_chat_session(db, user.user_id, session_id, body.title)
    if updated is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    return SessionSummaryOut(**updated)


@app.get("/memory/{session_id}", response_model=SessionMemoryResponse)
async def get_session_memory(
    session_id: str = FastApiPath(..., pattern=SESSION_ID_PATTERN),
    limit: int | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    lim = _bounded_limit(limit)
    messages, title, total = await list_session_messages(db, user.user_id, session_id, limit=lim, offset=offset)
    return SessionMemoryResponse(
        session_id=session_id,
        title=title,
        total=total,
        limit=lim,
        offset=offset,
        messages=messages,
    )


@app.get("/metrics/summary", response_model=MetricsSummaryResponse)
async def metrics_summary(
    window_days: int | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    max_days = settings.observability.metrics_max_window_days
    days = window_days if window_days is not None else settings.observability.metrics_default_window_days
    if days < 1 or days > max_days:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"window_days must be between 1 and {max_days}.",
        )
    summary = await get_metrics_summary(db, user.user_id, window_days=days)
    return MetricsSummaryResponse(**summary)


@app.delete("/memory/{session_id}")
async def clear_memory(
    session_id: str = FastApiPath(..., pattern=SESSION_ID_PATTERN),
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    _enforce_maintenance_writable(await get_effective_runtime_flags())
    deleted: dict[str, int | bool] = {}
    errors: dict[str, str] = {}

    try:
        deleted["db_history"] = await clear_session_history(db, user.user_id, session_id)
    except Exception as e:
        errors["db_history"] = str(e)

    try:
        deleted["db_sessions"] = await delete_chat_session(db, user.user_id, session_id)
    except Exception as e:
        errors["db_sessions"] = str(e)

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


@app.get("/account/export", response_model=AccountExportResponse)
async def export_account(
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    data = await export_user_data(db, user.user_id)
    safe_id = re.sub(r"[^A-Za-z0-9._-]", "_", user.user_id)[:64]
    response.headers["Content-Disposition"] = f'attachment; filename="account-export-{safe_id}.json"'
    return AccountExportResponse(
        exported_at=datetime.now(UTC).isoformat(),
        account=AuthMeResponse(
            user_id=user.user_id,
            is_owner=user.is_owner,
            is_demo=user.is_demo,
            auth_method=user.auth_method,
        ),
        **data,
    )


@app.delete("/account", response_model=AccountDeleteResponse)
async def delete_account(
    user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    _enforce_maintenance_writable(await get_effective_runtime_flags())
    deleted: dict[str, int | bool] = {}
    errors: dict[str, str] = {}

    try:
        db_counts = await delete_all_user_data(db, user.user_id)
        deleted.update(db_counts)
    except Exception as e:
        errors["postgres"] = str(e)

    try:
        deleted["redis_keys"] = await clear_hot_memory(user.user_id, session_id=None)
    except Exception as e:
        errors["redis"] = str(e)

    qdrant_ok, qdrant_err = await delete_user_vectors(user.user_id)
    deleted["qdrant_vectors"] = qdrant_ok
    if not qdrant_ok and qdrant_err:
        errors["qdrant"] = qdrant_err

    if user.auth_method == "supabase":
        supa_ok, supa_err = await delete_supabase_auth_user(user.user_id)
        deleted["supabase_user"] = supa_ok
        if not supa_ok and supa_err:
            errors["supabase_auth"] = supa_err
    else:
        deleted["supabase_user"] = False

    return AccountDeleteResponse(
        message="Account data deleted." if not errors else "Account deletion completed with partial errors.",
        partial_failure=bool(errors),
        deleted=deleted,
        errors=errors,
    )
