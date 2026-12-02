from typing import Literal
from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import text

from app.config import get_settings
from app.core.pipeline import run_turn
from app.db.postgres import get_session_factory
from app.db.redis_client import get_redis

router = APIRouter(prefix="/api", tags=["ops"])

DEMO_SCENARIOS = {
    "faq": "Hi, do you accept Cash on Delivery and what is the delivery time for Mumbai?",
    "pii_order": "My phone is 9876543210, email is rahul@gmail.com. Where is my order #4821?",
    "escalation": "₹4,500 got deducted twice on UPI (rahul@okhdfcbank)! Filing a consumer court complaint.",
}


class SimulateRequest(BaseModel):
    scenario: Literal["faq", "pii_order", "escalation"]
    raw_text: str | None = None
    dry_run: bool = True


@router.get("/audit-logs")
async def get_audit_logs(limit: int = Query(default=25, ge=1, le=100)) -> list[dict]:
    sql = text(
        """
        SELECT
            id, turn_id::text, conversation_id, channel, raw_preview_ephemeral,
            redacted_input, bot_reply, pii_types_detected, pii_count,
            pii_leaked_count, disposition, escalation_reason, rag_top_score,
            latency_ms, input_tokens, output_tokens, estimated_cost_inr::float,
            chatwoot_url, created_at
        FROM audit_logs
        ORDER BY created_at DESC
        LIMIT :limit
        """
    )
    async with get_session_factory()() as session:
        rows = (await session.execute(sql, {"limit": limit})).mappings().all()
    return [dict(r) for r in rows]


@router.get("/metrics")
async def get_metrics() -> dict:
    settings = get_settings()
    sql = text(
        """
        SELECT
            COUNT(*)::int AS total_turns,
            COUNT(*) FILTER (WHERE disposition IN ('automated', 'tool_lookup'))::int AS auto_resolved,
            COUNT(*) FILTER (WHERE disposition = 'escalated')::int AS escalated_count,
            COALESCE(SUM(pii_count), 0)::int AS total_pii_scrubbed,
            COALESCE(SUM(pii_leaked_count), 0)::int AS pii_leaked_total,
            COALESCE(ROUND(AVG(latency_ms)), 0)::int AS avg_latency_ms,
            COALESCE(ROUND(AVG(estimated_cost_inr)::numeric, 4), 0)::float AS avg_ai_cost_inr,
            COALESCE(SUM(estimated_cost_inr), 0)::float AS total_ai_cost_inr
        FROM audit_logs
        """
    )
    async with get_session_factory()() as session:
        row = dict((await session.execute(sql)).mappings().one())

    total = row["total_turns"]
    auto_resolved = row["auto_resolved"]
    auto_resolved_pct = round((auto_resolved / total) * 100, 1) if total > 0 else 0.0
    savings = round((auto_resolved * settings.HUMAN_TICKET_COST_INR) - row["total_ai_cost_inr"], 2)

    return {
        "total_turns": total,
        "auto_resolved_pct": auto_resolved_pct,
        "escalated_count": row["escalated_count"],
        "total_pii_scrubbed": row["total_pii_scrubbed"],
        "pii_leaked_total": row["pii_leaked_total"],
        "avg_latency_ms": row["avg_latency_ms"],
        "avg_ai_cost_inr": row["avg_ai_cost_inr"],
        "estimated_savings_inr": max(savings, 0.0),
    }


@router.post("/simulate")
async def simulate_scenario(req: SimulateRequest) -> dict:
    text_to_run = req.raw_text or DEMO_SCENARIOS[req.scenario]
    conv_id = {"faq": 101, "pii_order": 102, "escalation": 103}[req.scenario]
    return await run_turn(
        conversation_id=conv_id,
        raw_text=text_to_run,
        redis_client=get_redis(),
        is_simulation=True,
        dry_run=req.dry_run,
    )