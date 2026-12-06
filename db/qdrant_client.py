import asyncio
import uuid

from core.config import settings
from core.logger import logger

_qdrant_client = None
_qdrant_client_key: tuple[str, str, int] | None = None
_genai_client = None
_genai_api_key: str | None = None


def _is_transient_error(exc: Exception) -> bool:
    return isinstance(exc, TimeoutError | asyncio.TimeoutError | ConnectionError | OSError)


def _get_genai_client():
    global _genai_client, _genai_api_key
    from google import genai

    if _genai_client is None or _genai_api_key != settings.gemini_api_key:
        _genai_client = genai.Client(api_key=settings.gemini_api_key)
        _genai_api_key = settings.gemini_api_key
    return _genai_client


async def get_qdrant():
    global _qdrant_client, _qdrant_client_key
    from qdrant_client import AsyncQdrantClient

    loop_id = id(asyncio.get_running_loop())
    q_cfg = settings.qdrant
    target_key = (q_cfg.url, q_cfg.api_key, loop_id)
    if _qdrant_client is None or _qdrant_client_key != target_key:
        # Close only if belonging to the same live event loop
        if _qdrant_client is not None and _qdrant_client_key and _qdrant_client_key[2] == loop_id:
            try:
                await asyncio.wait_for(_qdrant_client.close(), timeout=q_cfg.close_timeout)
            except Exception:
                pass
        client_kwargs: dict = {
            "url": q_cfg.url,
            "timeout": q_cfg.client_timeout,
            "check_compatibility": False,
        }
        if q_cfg.api_key:
            client_kwargs["api_key"] = q_cfg.api_key
        _qdrant_client = AsyncQdrantClient(**client_kwargs)
        _qdrant_client_key = target_key
    return _qdrant_client


async def close_qdrant():
    global _qdrant_client, _qdrant_client_key
    if _qdrant_client is not None:
        loop_id = id(asyncio.get_running_loop())
        client = _qdrant_client
        key = _qdrant_client_key
        _qdrant_client = None
        _qdrant_client_key = None
        if key and key[2] == loop_id:
            try:
                await asyncio.wait_for(client.close(), timeout=settings.qdrant.close_timeout)
            except Exception:
                pass


def reset_qdrant_clients():
    global _qdrant_client, _qdrant_client_key, _genai_client, _genai_api_key
    _qdrant_client = None
    _qdrant_client_key = None
    _genai_client = None
    _genai_api_key = None


async def check_qdrant_health() -> str:
    try:
        client = await get_qdrant()
        await asyncio.wait_for(client.get_collections(), timeout=settings.qdrant.op_timeout)
        return "ok"
    except Exception as e:
        return f"error: {str(e)[:40]}"


async def ensure_collection():
    from qdrant_client.models import Distance, PayloadSchemaType, VectorParams

    client = await get_qdrant()
    try:
        await asyncio.wait_for(client.get_collection(settings.qdrant_collection), timeout=settings.qdrant.op_timeout)
    except Exception:
        await asyncio.wait_for(
            client.create_collection(
                collection_name=settings.qdrant_collection,
                vectors_config=VectorParams(size=settings.qdrant_vector_size, distance=Distance.COSINE),
            ),
            timeout=settings.qdrant.op_timeout,
        )
        logger.info(f"Qdrant collection created: {settings.qdrant_collection}")

    for field_name in ("user_id", "agent", "session_id"):
        try:
            await asyncio.wait_for(
                client.create_payload_index(
                    collection_name=settings.qdrant_collection,
                    field_name=field_name,
                    field_schema=PayloadSchemaType.KEYWORD,
                ),
                timeout=settings.qdrant.op_timeout,
            )
        except Exception as exc:
            logger.debug(f"Qdrant payload index check for '{field_name}': {exc}")


def _embed_text(text: str) -> list[float]:
    from google.genai import types

    client = _get_genai_client()
    result = client.models.embed_content(
        model=settings.gemini_embedding_model,
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=settings.qdrant_vector_size),
    )
    [embedding_obj] = result.embeddings
    return list(embedding_obj.values)


_ORIG_EMBED_TEXT = _embed_text


async def _aembed_text(text: str) -> list[float]:
    if _embed_text is not _ORIG_EMBED_TEXT:
        return _embed_text(text)
    from google.genai import types

    client = _get_genai_client()
    result = await client.aio.models.embed_content(
        model=settings.gemini_embedding_model,
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=settings.qdrant_vector_size),
    )
    [embedding_obj] = result.embeddings
    return list(embedding_obj.values)


async def store_memory(user_id: str, agent: str, session_id: str, text: str):
    if not user_id or not text or not text.strip():
        return
    try:
        capped = text[:settings.qdrant.store_max_chars]
        embedding = await asyncio.wait_for(_aembed_text(capped), timeout=settings.qdrant.op_timeout)
        from qdrant_client.models import PointStruct

        pid = str(uuid.uuid4())
        client = await get_qdrant()
        point = PointStruct(
            id=pid,
            vector=embedding,
            payload={"user_id": user_id, "agent": agent, "session_id": session_id, "text": capped},
        )
        for attempt in range(2):
            try:
                await asyncio.wait_for(
                    client.upsert(collection_name=settings.qdrant_collection, points=[point]),
                    timeout=settings.qdrant.op_timeout,
                )
                break
            except Exception as exc:
                if attempt == 0 and _is_transient_error(exc):
                    await asyncio.sleep(settings.qdrant.retry_backoff_seconds)
                    continue
                raise
    except Exception as e:
        logger.warning(f"Qdrant store failed: {e}")


async def search_memory(user_id: str, agent: str, query: str, limit: int | None = None) -> list[str]:
    if not user_id or not query or not query.strip():
        return []
    lim = limit if limit is not None else settings.qdrant.search_limit
    try:
        embedding = await asyncio.wait_for(
            _aembed_text(query[:settings.qdrant.query_max_chars]),
            timeout=settings.qdrant.op_timeout,
        )
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        client = await get_qdrant()
        q_filter = Filter(
            must=[
                FieldCondition(key="user_id", match=MatchValue(value=user_id)),
                FieldCondition(key="agent", match=MatchValue(value=agent)),
            ]
        )
        response = None
        for attempt in range(2):
            try:
                response = await asyncio.wait_for(
                    client.query_points(
                        collection_name=settings.qdrant_collection,
                        query=embedding,
                        query_filter=q_filter,
                        limit=lim,
                    ),
                    timeout=settings.qdrant.op_timeout,
                )
                break
            except Exception as exc:
                if attempt == 0 and _is_transient_error(exc):
                    await asyncio.sleep(settings.qdrant.retry_backoff_seconds)
                    continue
                raise
        return [
            p.payload["text"]
            for p in response.points
            if p.score is not None and p.score >= settings.qdrant_score_threshold and p.payload and "text" in p.payload
        ]
    except Exception as e:
        logger.warning(f"Qdrant search failed: {e}")
        return []


async def delete_user_vectors(user_id: str, session_id: str | None = None) -> tuple[bool, str]:
    if not user_id:
        return False, "Missing user_id"
    try:
        from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

        conditions = [FieldCondition(key="user_id", match=MatchValue(value=user_id))]
        if session_id:
            conditions.append(FieldCondition(key="session_id", match=MatchValue(value=session_id)))

        client = await get_qdrant()
        await asyncio.wait_for(
            client.delete(
                collection_name=settings.qdrant_collection,
                points_selector=FilterSelector(filter=Filter(must=conditions)),
            ),
            timeout=settings.qdrant.op_timeout,
        )
        return True, ""
    except Exception as e:
        logger.warning(f"Qdrant delete failed: {e}")
        return False, str(e)
