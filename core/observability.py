import functools
import os
import time

from core.config import settings
from core.logger import logger


def setup_langsmith():
    if not settings.langsmith_api_key:
        return
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"]     = settings.langsmith_api_key
    os.environ["LANGCHAIN_PROJECT"]     = settings.langsmith_project
    logger.info(f"LangSmith tracing → project: {settings.langsmith_project}")


def get_langfuse():
    if not settings.langfuse_public_key:
        return None
    try:
        from langfuse import Langfuse
        return Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
    except Exception as e:
        logger.warning(f"Langfuse init failed: {e}")
        return None


def trace_agent_call(agent_name: str):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            lf    = get_langfuse()
            start = time.perf_counter()
            trace = None
            if lf:
                try:
                    msg   = args[1] if len(args) > 1 else kwargs.get("user_message", "")
                    trace = lf.trace(name=agent_name, input=msg)
                except Exception:
                    pass
            try:
                result     = func(*args, **kwargs)
                latency_ms = int((time.perf_counter() - start) * 1000)
                if trace:
                    try:
                        trace.update(output=result, metadata={"latency_ms": latency_ms})
                    except Exception:
                        pass
                logger.debug(f"{agent_name} responded in {latency_ms}ms")
                return result
            except Exception as e:
                if trace:
                    try:
                        trace.update(output=str(e), metadata={"error": True})
                    except Exception:
                        pass
                raise
        return wrapper
    return decorator


setup_langsmith()
