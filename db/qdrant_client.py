import hashlib, time
from core.config import settings
from core.logger import logger

VECTOR_SIZE = 768

async def get_qdrant():
    from qdrant_client import AsyncQdrantClient
    return AsyncQdrantClient(url=settings.qdrant_url)

async def ensure_collection():
    from qdrant_client.models import Distance, VectorParams
    client = await get_qdrant()
    try:
        await client.get_collection(settings.qdrant_collection)
    except Exception:
        await client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )
        logger.info(f"Qdrant collection created")
    finally:
        await client.close()

async def store_memory(agent: str, session_id: str, text: str):
    try:
        import google.generativeai as genai
        genai.configure(api_key=settings.gemini_api_key)
        result = genai.embed_content(model="models/text-embedding-004", content=text)
        embedding = result["embedding"]
        from qdrant_client.models import PointStruct
        pid = int(hashlib.md5(f"{session_id}{text}{time.time()}".encode()).hexdigest(), 16) % (2**32)
        client = await get_qdrant()
        await client.upsert(
            collection_name=settings.qdrant_collection,
            points=[PointStruct(id=pid, vector=embedding,
                   payload={"agent":agent,"session_id":session_id,"text":text})]
        )
        await client.close()
    except Exception as e:
        logger.warning(f"Qdrant store failed: {e}")

async def search_memory(agent: str, query: str, limit: int = 3) -> list:
    try:
        import google.generativeai as genai
        genai.configure(api_key=settings.gemini_api_key)
        result = genai.embed_content(model="models/text-embedding-004", content=query)
        embedding = result["embedding"]
        from qdrant_client.models import Filter, FieldCondition, MatchValue
        client = await get_qdrant()
        results = await client.search(
            collection_name=settings.qdrant_collection,
            query_vector=embedding,
            query_filter=Filter(must=[FieldCondition(key="agent", match=MatchValue(value=agent))]),
            limit=limit,
        )
        await client.close()
        return [r.payload["text"] for r in results if r.score > 0.75]
    except Exception as e:
        logger.warning(f"Qdrant search failed: {e}")
        return []