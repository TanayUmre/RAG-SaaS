from hashlib import sha256
from time import time

from fastapi import HTTPException, Request
from sqlalchemy import BigInteger, Column, Index, Integer, MetaData, String, Table, text
from sqlalchemy.engine import Engine
from sqlalchemy.schema import CreateIndex, CreateTable

windows = Table(
    "rag_rate_windows", MetaData(),
    Column("scope", String(32), primary_key=True),
    Column("actor", String(64), primary_key=True),
    Column("bucket", BigInteger, primary_key=True),
    Column("hits", Integer, nullable=False),
)
expiry_index = Index("rag_rate_windows_bucket_idx", windows.c.bucket)


class RateLimiter:
    def __init__(self, engine: Engine):
        self.engine = engine
        with engine.begin() as connection:
            if engine.dialect.name == "postgresql":
                connection.execute(text("SELECT pg_advisory_xact_lock(27412038)"))
            connection.execute(CreateTable(windows, if_not_exists=True))
            connection.execute(CreateIndex(expiry_index, if_not_exists=True))

    def allow(self, scope: str, actor: str, maximum: int) -> tuple[bool, int]:
        bucket, elapsed = divmod(int(time()), 60)
        fingerprint = sha256(actor.encode()).hexdigest()
        with self.engine.begin() as connection:
            hits = connection.execute(text("""
                INSERT INTO rag_rate_windows (scope, actor, bucket, hits)
                VALUES (:scope, :actor, :bucket, 1)
                ON CONFLICT (scope, actor, bucket) DO UPDATE
                SET hits = rag_rate_windows.hits + 1 WHERE rag_rate_windows.hits < :maximum
                RETURNING hits
            """), {"scope": scope, "actor": fingerprint, "bucket": bucket, "maximum": maximum}).scalar()
            connection.execute(windows.delete().where(windows.c.bucket < bucket - 1))
        return hits is not None, 60 - elapsed


def enforce_rate_limit(request: Request, scope: str, maximum: int, *, user_id: str | None = None) -> None:
    actor = user_id or (request.client.host if request.client else "unknown")
    allowed, retry_after = request.app.state.rate_limiter.allow(scope, actor, maximum)
    if not allowed:
        raise HTTPException(429, "Too many requests. Try again shortly.", headers={"Retry-After": str(retry_after)})
