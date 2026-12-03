import argparse
import functools
import os
import time
from contextlib import ExitStack, contextmanager

from core.config import settings
from core.guardrails import redact_pii
from core.logger import logger

_langfuse_client = None
_langfuse_cfg: tuple[str, str, str] | None = None


def setup_langsmith():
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
        stack.enter_context(propagate_attributes(user_id=user_id, session_id=session_id, trace_name=name))
    except Exception as e:
        logger.warning(f"Langfuse tracing setup failed gracefully: {e}")
        stack.close()
        obs = None

    with stack:
        yield obs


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
                    as_type="span", name=agent_name, input=safe_input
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


setup_langsmith()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Observability and model health checks")
    parser.add_argument("--check-models", action="store_true", help="Probe configured Groq and Gemini models")
    parsed = parser.parse_args()
    if parsed.check_models:
        results = check_models_live()
        print(results)
        if any(v != "ok" for v in results.values()):
            raise SystemExit(1)
