import argparse
import functools
import os
import time
from contextlib import ExitStack, asynccontextmanager, contextmanager

from core.config import settings
from core.guardrails import redact_pii
from core.logger import logger
from core.request_context import get_request_id

_langfuse_client = None
_langfuse_cfg: tuple[str, str, str] | None = None


def scrub_sentry_event(event: dict, hint: dict | None = None) -> dict:
    """Scrub auth headers, cookies, passwords, and PII from Sentry error payloads before transmission."""
    _ = hint
    req = event.get("request")
    if isinstance(req, dict):
        headers = req.get("headers")
        if isinstance(headers, dict):
            for k in list(headers.keys()):
                if k.lower() in {"authorization", "cookie", "set-cookie", "x-api-key", "x-supabase-auth"}:
                    headers[k] = "[Filtered]"
        data = req.get("data")
        if isinstance(data, dict):
            for secret_key in list(data.keys()):
                if any(tok in secret_key.lower() for tok in ("password", "token", "secret", "key", "jwt")):
                    data[secret_key] = "[Filtered]"
                elif isinstance(data[secret_key], str):
                    data[secret_key] = redact_pii(data[secret_key])
        elif isinstance(data, str):
            req["data"] = redact_pii(data)

    user_ctx = event.get("user")
    if isinstance(user_ctx, dict):
        user_ctx.pop("email", None)
        user_ctx.pop("ip_address", None)

    exc_block = event.get("exception")
    if isinstance(exc_block, dict):
        for val in exc_block.get("values") or []:
            if isinstance(val, dict) and isinstance(val.get("value"), str):
                val["value"] = redact_pii(val["value"])

    msg = event.get("message")
    if isinstance(msg, str):
        event["message"] = redact_pii(msg)

    return event


def setup_error_tracking() -> bool:
    """Optionally initialize Sentry SDK with client-side PII scrubbing when SENTRY_DSN is set."""
    obs = settings.observability
    dsn = (obs.sentry_dsn or "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=dsn,
            environment=settings.app_env,
            release=settings.app_version,
            send_default_pii=obs.sentry_send_default_pii,
            traces_sample_rate=obs.sentry_traces_sample_rate,
            before_send=scrub_sentry_event,
        )
        logger.info("Sentry error tracking enabled (PII scrubbing active)")
        return True
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed; skipping error tracking init")
        return False
    except Exception as exc:
        logger.warning(f"Sentry init failed: {exc}")
        return False


def setup_langsmith():
    """Enable LangChain/LangGraph tracing env vars (uses transitive `langsmith` from `langchain-core`)."""
    if not settings.langsmith_api_key:
        return
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
    logger.info(f"LangSmith tracing → project: {settings.langsmith_project}")


def get_langfuse():
    """Returns a reused Langfuse v4 client when configured, or None if disabled."""
    global _langfuse_client, _langfuse_cfg
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return None
    cfg = (settings.langfuse_public_key, settings.langfuse_secret_key, settings.langfuse_host)
    if _langfuse_client is not None and _langfuse_cfg == cfg:
        return _langfuse_client
    try:
        from langfuse import Langfuse

        _langfuse_client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
        _langfuse_cfg = cfg
        return _langfuse_client
    except Exception as e:
        logger.warning(f"Langfuse init failed: {e}")
        return None


def reset_langfuse_client():
    global _langfuse_client, _langfuse_cfg
    _langfuse_client = None
    _langfuse_cfg = None


def shutdown_observability():
    global _langfuse_client, _langfuse_cfg
    if _langfuse_client is not None:
        try:
            _langfuse_client.flush()
        except Exception as e:
            logger.warning(f"Langfuse flush failed: {e}")
        try:
            _langfuse_client.shutdown()
        except Exception as e:
            logger.warning(f"Langfuse shutdown failed: {e}")
        finally:
            _langfuse_client = None
            _langfuse_cfg = None


def update_trace_span(
    span,
    *,
    output: str | None = None,
    error: Exception | str | None = None,
    metadata: dict | None = None,
) -> None:
    """Safely update an active Langfuse observation while redacting PII."""
    if span is None or not hasattr(span, "update"):
        return
    kwargs: dict = {}
    if output is not None:
        kwargs["output"] = redact_pii(str(output), max_len=settings.telemetry_input_max_len)
    if error is not None:
        err_text = redact_pii(str(error), max_len=settings.telemetry_error_max_len)
        kwargs["level"] = "ERROR"
        kwargs["status_message"] = err_text
        kwargs["metadata"] = {**(metadata or {}), "error": True}
    elif metadata:
        kwargs["metadata"] = metadata
    if not kwargs:
        return
    try:
        span.update(**kwargs)
    except Exception as exc:
        logger.debug(f"Langfuse span update skipped: {exc}")


@contextmanager
def trace_request(name: str, user_id: str, session_id: str, input_text: str = ""):
    """Traces a request span using Langfuse Python SDK v4 with PII redaction."""
    lf = get_langfuse()
    if lf is None:
        yield None
        return

    safe_input = redact_pii(input_text, max_len=settings.telemetry_input_max_len)
    stack = ExitStack()
    obs = None
    try:
        from langfuse import propagate_attributes

        obs = stack.enter_context(lf.start_as_current_observation(as_type="span", name=name, input=safe_input))
        stack.enter_context(
            propagate_attributes(
                user_id=user_id,
                session_id=session_id,
                trace_name=name,
                environment=settings.app_env,
                metadata={"request_id": get_request_id()},
            )
        )
    except Exception as e:
        logger.warning(f"Langfuse tracing setup failed gracefully: {e}")
        stack.close()
        obs = None

    with stack:
        try:
            yield obs
        except Exception as exc:
            update_trace_span(obs, error=exc)
            raise


@asynccontextmanager
async def trace_agent_span(agent_name: str, user_message: str = ""):
    """Async agent span wrapper for Langfuse v4 with PII redaction."""
    lf = get_langfuse()
    if lf is None:
        yield None
        return

    safe_input = redact_pii(str(user_message), max_len=settings.telemetry_input_max_len)
    start = time.perf_counter()
    span = None
    stack = ExitStack()
    try:
        span = stack.enter_context(
            lf.start_as_current_observation(as_type="agent", name=agent_name, input=safe_input)
        )
    except Exception as exc:
        logger.warning(f"Langfuse async agent span setup failed: {exc}")
        stack.close()
        span = None

    with stack:
        try:
            yield span
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            update_trace_span(span, error=exc, metadata={"latency_ms": latency_ms})
            raise


def trace_llm_generation(
    name: str,
    telemetry: dict,
    *,
    input_text: str = "",
    output_text: str = "",
    metadata: dict | None = None,
    error: Exception | str | None = None,
) -> None:
    """Record a nested Langfuse generation observation with model, usage_details, and cost_details."""
    lf = get_langfuse()
    if lf is None:
        return
    safe_in = redact_pii(input_text, max_len=settings.telemetry_input_max_len)
    safe_out = (
        redact_pii(str(error), max_len=settings.telemetry_error_max_len)
        if error is not None
        else redact_pii(output_text, max_len=settings.telemetry_input_max_len)
    )
    in_tok = int(telemetry.get("input_tokens", 0))
    out_tok = int(telemetry.get("output_tokens", 0))
    tot_tok = int(telemetry.get("total_tokens", in_tok + out_tok))
    cost_usd = float(telemetry.get("cost_usd", 0.0))
    obs_meta = {
        "provider": telemetry.get("provider", "unknown"),
        "fallback_used": bool(telemetry.get("fallback_used", False)),
        "tokens_estimated": bool(telemetry.get("tokens_estimated", True)),
        "latency_ms": int(telemetry.get("latency_ms", 0)),
        "request_id": get_request_id(),
        **(metadata or {}),
    }
    try:
        kwargs: dict = {
            "as_type": "generation",
            "name": name,
            "model": telemetry.get("model"),
            "input": safe_in,
            "output": safe_out,
            "usage_details": {"input": in_tok, "output": out_tok, "total": tot_tok},
            "cost_details": {"total": cost_usd},
            "metadata": obs_meta,
        }
        if error is not None:
            kwargs["level"] = "ERROR"
            kwargs["status_message"] = safe_out
        with lf.start_as_current_observation(**kwargs):
            pass
    except Exception as exc:
        logger.debug(f"Langfuse generation log skipped: {exc}")


def trace_agent_call(agent_name: str):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            lf = get_langfuse()
            start = time.perf_counter()
            raw_msg = args[1] if len(args) > 1 else kwargs.get("user_message", "")
            safe_input = redact_pii(str(raw_msg), max_len=settings.telemetry_input_max_len)
            if lf is None:
                result = func(*args, **kwargs)
                latency_ms = int((time.perf_counter() - start) * 1000)
                logger.debug(f"{agent_name} responded in {latency_ms}ms")
                return result

            try:
                with lf.start_as_current_observation(
                    as_type="agent", name=agent_name, input=safe_input
                ) as span:
                    try:
                        result = func(*args, **kwargs)
                        latency_ms = int((time.perf_counter() - start) * 1000)
                        span.update(
                            output=redact_pii(str(result), max_len=settings.telemetry_input_max_len),
                            metadata={"latency_ms": latency_ms},
                        )
                        logger.debug(f"{agent_name} responded in {latency_ms}ms")
                        return result
                    except Exception as exc:
                        span.update(output=redact_pii(str(exc), max_len=settings.telemetry_error_max_len), metadata={"error": True})
                        raise
            except Exception:
                raise

        return wrapper

    return decorator


def _extract_raw_usage_counts(ai_msg: object | None) -> tuple[int, int, int] | None:
    if ai_msg is None:
        return None
    usage = getattr(ai_msg, "usage_metadata", None)
    if isinstance(usage, dict):
        in_tok = int(usage.get("input_tokens") or 0)
        out_tok = int(usage.get("output_tokens") or 0)
        tot_tok = int(usage.get("total_tokens") or (in_tok + out_tok))
        if in_tok > 0 or out_tok > 0 or tot_tok > 0:
            return in_tok, out_tok, tot_tok
    resp_meta = getattr(ai_msg, "response_metadata", None)
    if isinstance(resp_meta, dict):
        tok_usage = resp_meta.get("token_usage") or resp_meta.get("usage")
        if isinstance(tok_usage, dict):
            in_tok = int(tok_usage.get("prompt_tokens") or tok_usage.get("input_tokens") or 0)
            out_tok = int(tok_usage.get("completion_tokens") or tok_usage.get("output_tokens") or 0)
            tot_tok = int(tok_usage.get("total_tokens") or (in_tok + out_tok))
            if in_tok > 0 or out_tok > 0 or tot_tok > 0:
                return in_tok, out_tok, tot_tok
    return None


def extract_token_usage(
    ai_msg: object | None,
    *,
    prompt_text: str = "",
    output_text: str = "",
    model: str | None = None,
) -> dict:
    """Return actual provider token counts when returned, otherwise marked char-based estimates."""
    model_id = model or settings.groq_model
    counts = _extract_raw_usage_counts(ai_msg)
    if counts is not None:
        in_tok, out_tok, tot_tok = counts
        tokens_estimated = False
    else:
        divisor = settings.llm.approx_chars_per_token
        in_tok = max(1, len(prompt_text) // divisor) if prompt_text else 0
        out_tok = max(1, len(output_text) // divisor) if output_text else 0
        tot_tok = in_tok + out_tok
        tokens_estimated = True

    cost_usd = round(
        settings.pricing.estimate_cost_usd(model_id, in_tok, out_tok),
        settings.observability.telemetry_cost_precision,
    )
    return {
        "model": model_id,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": tot_tok,
        "tokens_estimated": tokens_estimated,
        "cost_usd": cost_usd,
    }


def check_models_live() -> dict[str, str]:
    """Scheduled/CLI probe checking primary Groq and fallback Gemini model availability."""
    status: dict[str, str] = {}
    try:
        from langchain_groq import ChatGroq

        groq = ChatGroq(
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            temperature=settings.telemetry_probe_temperature,
            max_tokens=settings.telemetry_probe_max_tokens,
            timeout=settings.telemetry_probe_timeout_seconds,
        )
        groq.invoke("Reply OK")
        status["groq"] = "ok"
    except Exception as e:
        status["groq"] = f"error: {str(e)[:80]}"

    try:
        from langchain_google_genai import ChatGoogleGenerativeAI

        gemini = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.gemini_api_key,
            temperature=settings.telemetry_probe_temperature,
            max_output_tokens=settings.telemetry_probe_max_tokens,
            timeout=settings.telemetry_probe_timeout_seconds,
        )
        gemini.invoke("Reply OK")
        status["gemini"] = "ok"
    except Exception as e:
        status["gemini"] = f"error: {str(e)[:80]}"
    return status


def check_langfuse_status() -> str:
    """Verify configured Langfuse client credentials via auth_check()."""
    lf = get_langfuse()
    if lf is None:
        return "disabled (set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY)"
    try:
        ok = lf.auth_check()
        return "ok" if ok else "error: auth_check returned false"
    except Exception as exc:
        return f"error: {str(exc)[:80]}"


setup_langsmith()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Observability and model health checks")
    parser.add_argument("--check-models", action="store_true", help="Probe configured Groq and Gemini models")
    parser.add_argument("--check-langfuse", action="store_true", help="Verify Langfuse credentials via auth_check")
    parsed = parser.parse_args()
    if parsed.check_models:
        results = check_models_live()
        print(results)
        if any(v != "ok" for v in results.values()):
            raise SystemExit(1)
    if parsed.check_langfuse:
        status_msg = check_langfuse_status()
        print({"langfuse": status_msg})
        if status_msg.startswith("error"):
            raise SystemExit(1)
