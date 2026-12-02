import time
import uuid
from dataclasses import asdict
import redis.asyncio as redis
from google import genai

from app.config import get_settings
from app.core.llm_agent import AgentResult, run_support_agent
from app.core.pii_scrubber import count_leaked_pii, save_to_vault, scrub_text
from app.core.rag import retrieve_policies
from app.core.risk_gate import evaluate_risk
from app.db.postgres import insert_audit_log
from app.integrations.chatwoot import ChatwootClient
from app.integrations.n8n import N8nClient

STATIC_ESCALATION_REPLY = (
    "I have flagged this as high priority and connected you with a support specialist. "
    "They are reviewing your case now."
)


async def _execute_escalation(
    *,
    chatwoot: ChatwootClient,
    n8n: N8nClient,
    turn_id: str,
    conversation_id: int,
    reason: str,
    redacted_text: str,
    entity_types: list[str],
    chatwoot_url: str,
) -> None:
    """Send calm customer reply, brief human via private note, pause bot, and alert n8n."""
    await chatwoot.send_message(conversation_id, STATIC_ESCALATION_REPLY, private=False)

    private_note = (
        f"[AI Escalation Summary]\n"
        f"Reason: {reason}\n"
        f"PII Types Scrubbed: {', '.join(entity_types) if entity_types else 'None'}\n"
        f"Redacted Message: {redacted_text}"
    )
    await chatwoot.send_message(conversation_id, private_note, private=True)
    await chatwoot.toggle_status(conversation_id, status="open")

    await n8n.send_escalation_alert(
        turn_id=turn_id,
        conversation_id=conversation_id,
        reason=reason,
        redacted_summary=redacted_text[:300],
        pii_types_detected=entity_types,
        chatwoot_url=chatwoot_url,
    )


async def run_turn(
    *,
    conversation_id: int,
    raw_text: str,
    redis_client: redis.Redis,
    turn_id: str | None = None,
    channel: str = "whatsapp",
    is_simulation: bool = False,
    dry_run: bool = False,
    genai_client: genai.Client | None = None,
    chatwoot_client: ChatwootClient | None = None,
    n8n_client: N8nClient | None = None,
    persist_audit: bool = True,
) -> dict:
    """Execute the complete privacy-first support pipeline for one merged customer turn."""
    start = time.perf_counter()
    settings = get_settings()
    turn_id = turn_id or str(uuid.uuid4())
    chatwoot = chatwoot_client or ChatwootClient()
    n8n = n8n_client or N8nClient()

    chatwoot_url = (
        f"{settings.FRONTEND_URL}/app/accounts/{settings.CHATWOOT_ACCOUNT_ID}"
        f"/conversations/{conversation_id}"
    )

    # 1. Always scrub locally FIRST so we never log raw customer PII
    scrub = scrub_text(raw_text)
    leaked_count = count_leaked_pii(scrub.redacted_text)
    raw_preview = raw_text if (is_simulation and settings.STORE_MODE == "demo") else None

    # 2. Deterministic Risk Gate (runs BEFORE calling Gemini)
    risk = evaluate_risk(raw_text)
    if risk.triggered:
        reason = risk.reason or "risk_gate_triggered"
        if not dry_run:
            await _execute_escalation(
                chatwoot=chatwoot,
                n8n=n8n,
                turn_id=turn_id,
                conversation_id=conversation_id,
                reason=reason,
                redacted_text=scrub.redacted_text,
                entity_types=scrub.entity_types,
                chatwoot_url=chatwoot_url,
            )

        latency_ms = int((time.perf_counter() - start) * 1000)
        if persist_audit:
            await insert_audit_log(
                turn_id=turn_id,
                conversation_id=conversation_id,
                channel=channel,
                raw_preview_ephemeral=raw_preview,
                redacted_input=scrub.redacted_text,
                bot_reply=STATIC_ESCALATION_REPLY,
                pii_types_detected=scrub.entity_types,
                pii_count=scrub.pii_count,
                pii_leaked_count=leaked_count,
                disposition="escalated",
                escalation_reason=reason,
                rag_top_score=None,
                latency_ms=latency_ms,
                input_tokens=0,
                output_tokens=0,
                estimated_cost_inr=0.0,
                chatwoot_url=chatwoot_url,
            )

        return {
            "turn_id": turn_id,
            "conversation_id": conversation_id,
            "disposition": "escalated",
            "escalation_reason": reason,
            "redacted_input": scrub.redacted_text,
            "raw_preview_ephemeral": raw_preview,
            "bot_reply": STATIC_ESCALATION_REPLY,
            "pii_types_detected": scrub.entity_types,
            "pii_count": scrub.pii_count,
            "pii_leaked_count": leaked_count,
            "rag_top_score": None,
            "tool_trace": [],
            "latency_ms": latency_ms,
            "estimated_cost_inr": 0.0,
        }

    # 3. Safety circuit breaker: never call Gemini if regex still detects PII
    if leaked_count > 0:
        raise RuntimeError(f"Privacy boundary violation: {leaked_count} PII entities remained after scrubbing")

    # 4. Vault real values in Redis (600s TTL) for blind tool lookup
    await save_to_vault(redis_client, turn_id, scrub.vault_map, ttl_seconds=600)

    # 5. Semantic RAG search using strictly redacted text
    rag_res = await retrieve_policies(scrub.redacted_text, genai_client=genai_client)

    # 6. Gemini reasoning + blind tool proxy
    agent_res: AgentResult = await run_support_agent(
        redacted_text=scrub.redacted_text,
        policy_chunks=rag_res.chunks,
        top_similarity=rag_res.top_score,
        turn_id=turn_id,
        redis_client=redis_client,
        genai_client=genai_client,
    )

    if agent_res.disposition == "escalated":
        bot_reply = STATIC_ESCALATION_REPLY
        if not dry_run:
            await _execute_escalation(
                chatwoot=chatwoot,
                n8n=n8n,
                turn_id=turn_id,
                conversation_id=conversation_id,
                reason=agent_res.escalation_reason or "ai_escalated",
                redacted_text=scrub.redacted_text,
                entity_types=scrub.entity_types,
                chatwoot_url=chatwoot_url,
            )
    else:
        bot_reply = agent_res.reply_text
        if not dry_run:
            await chatwoot.send_message(conversation_id, bot_reply, private=False)

    latency_ms = int((time.perf_counter() - start) * 1000)

    if persist_audit:
        await insert_audit_log(
            turn_id=turn_id,
            conversation_id=conversation_id,
            channel=channel,
            raw_preview_ephemeral=raw_preview,
            redacted_input=scrub.redacted_text,
            bot_reply=bot_reply,
            pii_types_detected=scrub.entity_types,
            pii_count=scrub.pii_count,
            pii_leaked_count=leaked_count,
            disposition=agent_res.disposition,
            escalation_reason=agent_res.escalation_reason,
            rag_top_score=rag_res.top_score,
            latency_ms=latency_ms,
            input_tokens=agent_res.input_tokens,
            output_tokens=agent_res.output_tokens,
            estimated_cost_inr=agent_res.estimated_cost_inr,
            chatwoot_url=chatwoot_url,
        )

    return {
        "turn_id": turn_id,
        "conversation_id": conversation_id,
        **asdict(agent_res),
        "bot_reply": bot_reply,
        "redacted_input": scrub.redacted_text,
        "raw_preview_ephemeral": raw_preview,
        "pii_types_detected": scrub.entity_types,
        "pii_count": scrub.pii_count,
        "pii_leaked_count": leaked_count,
        "rag_top_score": rag_res.top_score,
        "latency_ms": latency_ms,
    }