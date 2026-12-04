"""Local and portable backup/restore utility for application database tables and Qdrant vectors."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, delete, select
from sqlalchemy.ext.asyncio import create_async_engine

from core.config import settings
from db.postgres import Base, _build_engine_kwargs
from db.qdrant_client import ensure_collection, get_qdrant


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _coerce_column_value(col, raw: Any) -> Any:
    if raw is None:
        return None
    if (isinstance(col.type, DateTime) or isinstance(getattr(col.type, "impl", None), DateTime)) and isinstance(raw, str):
        return datetime.fromisoformat(raw)
    return raw


async def backup_database(out_file: Path, database_url: str | None = None) -> dict[str, int]:
    """Export all ORM table rows in dependency order into a portable JSON archive."""
    url = database_url or settings.database_url
    engine = create_async_engine(url, **_build_engine_kwargs(url))
    counts: dict[str, int] = {}
    payload: dict[str, Any] = {
        "created_at": datetime.now(UTC).isoformat(),
        "tables": {},
    }
    try:
        async with engine.connect() as conn:
            for table in Base.metadata.sorted_tables:
                rows = (await conn.execute(select(table))).mappings().all()
                serialized_rows = [{k: v for k, v in dict(r).items()} for r in rows]
                payload["tables"][table.name] = serialized_rows
                counts[table.name] = len(serialized_rows)
    finally:
        await engine.dispose()

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(payload, default=_json_default, indent=2), encoding="utf-8")
    return counts


async def restore_database(in_file: Path, database_url: str | None = None, *, clear_existing: bool = True) -> dict[str, int]:
    """Restore exported table rows into target database after schema creation/migrations."""
    url = database_url or settings.database_url
    raw = json.loads(in_file.read_text(encoding="utf-8"))
    tables_data: dict[str, list[dict[str, Any]]] = raw.get("tables", {})
    engine = create_async_engine(url, **_build_engine_kwargs(url))
    restored: dict[str, int] = {}
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            if clear_existing:
                for table in reversed(Base.metadata.sorted_tables):
                    await conn.execute(delete(table))
            for table in Base.metadata.sorted_tables:
                rows = tables_data.get(table.name, [])
                if not rows:
                    restored[table.name] = 0
                    continue
                coerced = [
                    {col.name: _coerce_column_value(col, row.get(col.name)) for col in table.columns if col.name in row}
                    for row in rows
                ]
                await conn.execute(table.insert(), coerced)
                restored[table.name] = len(coerced)
    finally:
        await engine.dispose()
    return restored


async def backup_qdrant_vectors(out_file: Path, client=None) -> int:
    """Export all Qdrant points (ids, vectors, payloads) for portability or disaster recovery."""
    qdrant = client or await get_qdrant()
    all_points: list[dict[str, Any]] = []
    next_offset = None
    while True:
        records, next_offset = await qdrant.scroll(
            collection_name=settings.qdrant_collection,
            limit=settings.rate_limit.pagination_default_limit,
            with_payload=True,
            with_vectors=True,
            offset=next_offset,
        )
        for pt in records:
            vec = pt.vector
            if isinstance(vec, list):
                vec_out = [float(x) for x in vec]
            else:
                vec_out = vec
            all_points.append({"id": str(pt.id), "vector": vec_out, "payload": dict(pt.payload or {})})
        if next_offset is None or not records:
            break

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(
        json.dumps({"collection": settings.qdrant_collection, "points": all_points}, indent=2),
        encoding="utf-8",
    )
    return len(all_points)


async def restore_qdrant_vectors(in_file: Path, client=None) -> int:
    """Ensure collection exists and upsert backed-up vectors + user_id payloads."""
    from qdrant_client.models import PointStruct

    data = json.loads(in_file.read_text(encoding="utf-8"))
    raw_points = data.get("points", [])
    if client is None:
        await ensure_collection()
        qdrant = await get_qdrant()
    else:
        qdrant = client

    points = [
        PointStruct(id=p["id"], vector=p["vector"], payload=p.get("payload", {}))
        for p in raw_points
    ]
    if points:
        await qdrant.upsert(collection_name=settings.qdrant_collection, points=points)
    return len(points)


async def run_cli(args: argparse.Namespace) -> dict[str, Any]:
    target_dir = Path(args.dir)
    db_file = target_dir / "db_backup.json"
    vec_file = target_dir / "qdrant_backup.json"

    if args.action == "backup":
        db_counts = await backup_database(db_file, database_url=args.database_url)
        vec_count = 0
        if not args.skip_qdrant:
            vec_count = await backup_qdrant_vectors(vec_file)
        return {"action": "backup", "db_tables": db_counts, "qdrant_points": vec_count}

    db_counts = await restore_database(db_file, database_url=args.database_url)
    vec_count = 0
    if not args.skip_qdrant and vec_file.exists():
        vec_count = await restore_qdrant_vectors(vec_file)
    return {"action": "restore", "db_tables": db_counts, "qdrant_points": vec_count}


def main() -> int:
    parser = argparse.ArgumentParser(description="Portable backup/restore for SQL tables and Qdrant vectors")
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("--dir", required=True, help="Backup directory path")
    parser.add_argument("--database-url", default=None, help="Optional override DATABASE_URL")
    parser.add_argument("--skip-qdrant", action="store_true", help="Backup/restore database only")
    args = parser.parse_args()
    summary = asyncio.run(run_cli(args))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
