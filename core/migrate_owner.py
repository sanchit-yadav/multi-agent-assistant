import argparse
import asyncio

from sqlalchemy import update

from core.config import settings
from core.logger import logger
from db import postgres
from db.qdrant_client import get_qdrant
from db.redis_client import clear_hot_memory


async def migrate_owner_data(from_user_id: str, to_user_id: str) -> dict:
    """Reassign persisted SQL rows and Qdrant payloads from legacy USER_TOKENS owner ID to Supabase user UUID."""
    old_id = (from_user_id or "").strip()
    new_id = (to_user_id or "").strip()
    if not old_id or not new_id:
        raise ValueError("Both --from-user and --to-user must be non-empty.")
    if old_id == new_id:
        raise ValueError("--from-user and --to-user must be different.")

    db_rows = 0
    async with postgres.AsyncSessionLocal() as db:
        for model in (
            postgres.ConversationHistory,
            postgres.PendingAction,
            postgres.ActionLog,
            postgres.ErrorLog,
            postgres.UsageEvent,
        ):
            res = await db.execute(update(model).where(model.user_id == old_id).values(user_id=new_id))
            db_rows += res.rowcount or 0

        # Migrate chat_sessions while avoiding unique (user_id, session_id) collision
        old_sessions = (
            await db.execute(
                postgres.select(postgres.ChatSession).where(postgres.ChatSession.user_id == old_id)
            )
        ).scalars().all()
        existing_new_sids = set(
            (
                await db.execute(
                    postgres.select(postgres.ChatSession.session_id).where(postgres.ChatSession.user_id == new_id)
                )
            ).scalars().all()
        )
        for sess in old_sessions:
            if sess.session_id in existing_new_sids:
                await db.delete(sess)
            else:
                sess.user_id = new_id
                db_rows += 1
        await db.commit()

    redis_cleared = 0
    try:
        redis_cleared = await clear_hot_memory(old_id, session_id=None)
    except Exception as exc:
        logger.warning(f"Redis cleanup skipped during owner migration: {exc}")

    qdrant_updated = False
    try:
        from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

        client = await get_qdrant()
        await client.set_payload(
            collection_name=settings.qdrant_collection,
            payload={"user_id": new_id},
            points=FilterSelector(
                filter=Filter(must=[FieldCondition(key="user_id", match=MatchValue(value=old_id))])
            ),
        )
        qdrant_updated = True
    except Exception as exc:
        logger.warning(f"Qdrant payload migration skipped (offline or unavailable): {exc}")

    return {
        "from_user_id": old_id,
        "to_user_id": new_id,
        "db_rows": db_rows,
        "redis_cleared": redis_cleared,
        "qdrant_updated": qdrant_updated,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate persisted SQL records and Qdrant memories from legacy owner ID to Supabase user UUID."
    )
    parser.add_argument("--from-user", required=True, help="Legacy USER_TOKENS owner ID (e.g., owner-1)")
    parser.add_argument("--to-user", required=True, help="Target Supabase user UUID (sub claim)")
    args = parser.parse_args()
    result = asyncio.run(migrate_owner_data(args.from_user, args.to_user))
    print(
        f"Migrated owner data {result['from_user_id']} -> {result['to_user_id']}: "
        f"db_rows={result['db_rows']}, qdrant_updated={result['qdrant_updated']}, redis_cleared={result['redis_cleared']}"
    )
    print(f"Next: set OWNER_USER_ID=\"{result['to_user_id']}\" in your backend .env.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
