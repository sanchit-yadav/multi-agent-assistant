import asyncio
import hashlib
import time

from core.config import settings
from core.logger import logger


async def get_qdrant():
    from qdrant_client import AsyncQdrantClient

    return AsyncQdrantClient(url=settings.qdrant_url, timeout=2.0)


async def check_qdrant_health() -> str:
    client = None
    try:
        client = await get_qdrant()
        await client.get_collections()
        return "ok"
    except Exception as e:
        return f"error: {str(e)[:40]}"
    finally:
        if client is not None:
            try:
                await client.close()
            except Exception:
                pass


async def ensure_collection():
    from qdrant_client.models import Distance, VectorParams

    client = await get_qdrant()
    try:
        await client.get_collection(settings.qdrant_collection)
    except Exception:
        await client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=VectorParams(size=settings.qdrant_vector_size, distance=Distance.COSINE),
        )
        logger.info(f"Qdrant collection created: {settings.qdrant_collection}")
    finally:
        await client.close()


def _embed_text(text: str) -> list[float]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    result = client.models.embed_content(
        model=settings.gemini_embedding_model,
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=settings.qdrant_vector_size),
    )
    [embedding_obj] = result.embeddings
    return list(embedding_obj.values)


async def store_memory(agent: str, session_id: str, text: str):
    if not text or not text.strip():
        return
    client = None
    try:
        embedding = await asyncio.to_thread(_embed_text, text[:2000])
        from qdrant_client.models import PointStruct

        pid = int(hashlib.md5(f"{session_id}{text}{time.time()}".encode()).hexdigest(), 16) % (2**32)
        client = await get_qdrant()
        await client.upsert(
            collection_name=settings.qdrant_collection,
            points=[
                PointStruct(
                    id=pid,
                    vector=embedding,
                    payload={"agent": agent, "session_id": session_id, "text": text[:2000]},
                )
            ],
        )
    except Exception as e:
        logger.warning(f"Qdrant store failed: {e}")
    finally:
        if client is not None:
            try:
                await client.close()
            except Exception:
                pass


async def search_memory(agent: str, query: str, limit: int = 3) -> list[str]:
    if not query or not query.strip():
        return []
    client = None
    try:
        embedding = await asyncio.to_thread(_embed_text, query[:1000])
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        client = await get_qdrant()
        response = await client.query_points(
            collection_name=settings.qdrant_collection,
            query=embedding,
            query_filter=Filter(must=[FieldCondition(key="agent", match=MatchValue(value=agent))]),
            limit=limit,
        )
        return [
            p.payload["text"]
            for p in response.points
            if p.score is not None and p.score >= settings.qdrant_score_threshold and p.payload and "text" in p.payload
        ]
    except Exception as e:
        logger.warning(f"Qdrant search failed: {e}")
        return []
    finally:
        if client is not None:
            try:
                await client.close()
            except Exception:
                pass
