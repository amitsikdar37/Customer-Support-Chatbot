import json
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from app.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None

# Each SQL statement is run separately so psycopg executes DDL cleanly
_DDL_STATEMENTS = [
    "CREATE EXTENSION IF NOT EXISTS vector;",
    """
    CREATE TABLE IF NOT EXISTS policy_chunks (
        id SERIAL PRIMARY KEY,
        doc_name VARCHAR(120) NOT NULL,
        category VARCHAR(60) NOT NULL,
        content TEXT NOT NULL,
        embedding vector(768) NOT NULL,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_policy_chunks_embedding
        ON policy_chunks USING hnsw (embedding vector_cosine_ops);
    """,
    """
    CREATE TABLE IF NOT EXISTS audit_logs (
        id SERIAL PRIMARY KEY,
        turn_id UUID UNIQUE NOT NULL,
        conversation_id INTEGER NOT NULL,
        channel VARCHAR(40) NOT NULL DEFAULT 'whatsapp',
        raw_preview_ephemeral TEXT,
        redacted_input TEXT NOT NULL,
        bot_reply TEXT NOT NULL,
        pii_types_detected JSONB NOT NULL DEFAULT '[]'::jsonb,
        pii_count INTEGER NOT NULL DEFAULT 0,
        pii_leaked_count INTEGER NOT NULL DEFAULT 0,
        disposition VARCHAR(32) NOT NULL CHECK (disposition IN ('automated', 'tool_lookup', 'escalated')),
        escalation_reason VARCHAR(120),
        rag_top_score REAL,
        latency_ms INTEGER NOT NULL,
        input_tokens INTEGER NOT NULL DEFAULT 0,
        output_tokens INTEGER NOT NULL DEFAULT 0,
        estimated_cost_inr NUMERIC(8, 4) NOT NULL DEFAULT 0.0000,
        chatwoot_url TEXT,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );
    """,
]


def get_engine() -> AsyncEngine:
    """Create or return the shared async PostgreSQL engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(settings.FRONTDESK_DATABASE_URL, pool_pre_ping=True)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return a factory that hands out short-lived database sessions."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _session_factory


async def init_db() -> None:
    """Create tables and pgvector index on startup if they don't exist yet."""
    engine = get_engine()
    async with engine.begin() as conn:
        for stmt in _DDL_STATEMENTS:
            await conn.execute(text(stmt))


async def close_db() -> None:
    """Close all database connections cleanly when FastAPI shuts down."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def check_postgres_health() -> bool:
    """Run a tiny 'SELECT 1' ping to confirm Postgres is alive."""
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def insert_audit_log(
    *,
    turn_id: str,
    conversation_id: int,
    channel: str,
    raw_preview_ephemeral: str | None,
    redacted_input: str,
    bot_reply: str,
    pii_types_detected: list[str],
    pii_count: int,
    pii_leaked_count: int,
    disposition: str,
    escalation_reason: str | None,
    rag_top_score: float | None,
    latency_ms: int,
    input_tokens: int,
    output_tokens: int,
    estimated_cost_inr: float,
    chatwoot_url: str | None,
) -> None:
    """Write one privacy-compliant audit row to Postgres using safe parameterized SQL."""
    sql = text(
        """
        INSERT INTO audit_logs (
            turn_id, conversation_id, channel, raw_preview_ephemeral,
            redacted_input, bot_reply, pii_types_detected, pii_count,
            pii_leaked_count, disposition, escalation_reason, rag_top_score,
            latency_ms, input_tokens, output_tokens, estimated_cost_inr, chatwoot_url
        ) VALUES (
            CAST(:turn_id AS uuid), :conversation_id, :channel, :raw_preview_ephemeral,
            :redacted_input, :bot_reply, CAST(:pii_types_detected AS jsonb), :pii_count,
            :pii_leaked_count, :disposition, :escalation_reason, :rag_top_score,
            :latency_ms, :input_tokens, :output_tokens, :estimated_cost_inr, :chatwoot_url
        )
        """
    )
    async with get_session_factory()() as session:
        await session.execute(
            sql,
            {
                "turn_id": turn_id,
                "conversation_id": conversation_id,
                "channel": channel,
                "raw_preview_ephemeral": raw_preview_ephemeral,
                "redacted_input": redacted_input,
                "bot_reply": bot_reply,
                "pii_types_detected": json.dumps(pii_types_detected),
                "pii_count": pii_count,
                "pii_leaked_count": pii_leaked_count,
                "disposition": disposition,
                "escalation_reason": escalation_reason,
                "rag_top_score": rag_top_score,
                "latency_ms": latency_ms,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "estimated_cost_inr": estimated_cost_inr,
                "chatwoot_url": chatwoot_url,
            },
        )
        await session.commit()