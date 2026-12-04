import argparse
import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, func, or_, select

from core.config import settings
from core.logger import logger
from db import postgres
from db.qdrant_client import get_qdrant


async def run_retention_cleanup(*, session_maker=None) -> dict[str, int]:
    """
    Purge expired logs, idempotency keys, and inactive sessions/vectors without touching active users' data.
    """
    maker = session_maker or postgres.AsyncSessionLocal
    ret = settings.retention
    now = datetime.now(UTC)

    counts = {
        "expired_logs": 0,
        "expired_pending_actions": 0,
        "expired_idempotency_keys": 0,
        "expired_sessions": 0,
        "expired_messages": 0,
        "expired_vector_sessions": 0,
    }

    stale_pairs: list[tuple[str, str]] = []

    async with maker() as db:
        if ret.log_retention_days > 0:
            counts["expired_logs"] = await postgres.purge_expired_logs(db, retention_days=ret.log_retention_days)
            pa_cutoff = now - timedelta(days=ret.log_retention_days)
            r_pa = await db.execute(
                delete(postgres.PendingAction).where(
                    postgres.PendingAction.created_at < pa_cutoff,
                    postgres.PendingAction.status != "pending",
                )
            )
            counts["expired_pending_actions"] = r_pa.rowcount or 0

        idem_cutoff = now - timedelta(days=max(0, ret.idempotency_retention_days))
        r_idem = await db.execute(
            delete(postgres.IdempotencyRecord).where(
                or_(
                    postgres.IdempotencyRecord.expires_at < now,
                    postgres.IdempotencyRecord.created_at < idem_cutoff,
                )
            )
        )
        counts["expired_idempotency_keys"] = r_idem.rowcount or 0

        if ret.conversation_retention_days > 0:
            conv_cutoff = now - timedelta(days=ret.conversation_retention_days)
            agg_rows = (
                await db.execute(
                    select(
                        postgres.ConversationHistory.user_id,
                        postgres.ConversationHistory.session_id,
                        func.max(postgres.ConversationHistory.created_at),
                    ).group_by(
                        postgres.ConversationHistory.user_id,
                        postgres.ConversationHistory.session_id,
                    )
                )
            ).all()
            recent_sessions = {(uid, sid) for uid, sid, max_dt in agg_rows if max_dt and max_dt >= conv_cutoff}
            stale_from_history = {(uid, sid) for uid, sid, max_dt in agg_rows if uid and sid and max_dt and max_dt < conv_cutoff}

            stale_sess_rows = (
                await db.execute(
                    select(postgres.ChatSession.user_id, postgres.ChatSession.session_id).where(
                        postgres.ChatSession.updated_at < conv_cutoff
                    )
                )
            ).all()
            stale_set = stale_from_history | {(uid, sid) for uid, sid in stale_sess_rows if (uid, sid) not in recent_sessions}

            for uid, sid in stale_set:
                r_msg = await db.execute(
                    delete(postgres.ConversationHistory).where(
                        and_(
                            postgres.ConversationHistory.user_id == uid,
                            postgres.ConversationHistory.session_id == sid,
                        )
                    )
                )
                r_cs = await db.execute(
                    delete(postgres.ChatSession).where(
                        and_(
                            postgres.ChatSession.user_id == uid,
                            postgres.ChatSession.session_id == sid,
                        )
                    )
                )
                counts["expired_messages"] += r_msg.rowcount or 0
                counts["expired_sessions"] += r_cs.rowcount or 0
                stale_pairs.append((uid, sid))

        await db.commit()

    if stale_pairs and ret.vector_retention_days > 0:
        try:
            from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue

            qclient = await get_qdrant()
            for uid, sid in stale_pairs:
                await asyncio.wait_for(
                    qclient.delete(
                        collection_name=settings.qdrant_collection,
                        points_selector=FilterSelector(
                            filter=Filter(
                                must=[
                                    FieldCondition(key="user_id", match=MatchValue(value=uid)),
                                    FieldCondition(key="session_id", match=MatchValue(value=sid)),
                                ]
                            )
                        ),
                    ),
                    timeout=settings.qdrant.op_timeout,
                )
                counts["expired_vector_sessions"] += 1
        except Exception as exc:
            logger.warning(f"Qdrant retention vector cleanup skipped: {exc}")

    return counts


async def retention_worker(stop_event: asyncio.Event) -> None:
    interval = settings.retention.retention_cleanup_interval_seconds
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            break
        except TimeoutError:
            try:
                stats = await run_retention_cleanup()
                if any(stats.values()):
                    logger.info(f"Retention cleanup complete: {stats}")
            except Exception as exc:
                logger.warning(f"Scheduled retention cleanup failed: {exc}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Execute retention cleanup for expired logs, idempotency keys, and stale sessions.")
    parser.parse_args()
    summary = asyncio.run(run_retention_cleanup())
    print(f"Retention cleanup summary: {summary}")
