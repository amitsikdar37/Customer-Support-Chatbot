import logging
import httpx
from app.config import get_settings

logger = logging.getLogger(__name__)


class N8nClient:
    """Sends redacted escalation alerts to n8n (never sends raw PII)."""

    async def send_escalation_alert(
        self,
        *,
        turn_id: str,
        conversation_id: int,
        reason: str,
        redacted_summary: str,
        pii_types_detected: list[str],
        chatwoot_url: str,
    ) -> None:
        settings = get_settings()
        payload = {
            "turn_id": turn_id,
            "conversation_id": conversation_id,
            "reason": reason,
            "redacted_summary": redacted_summary,
            "pii_types_detected": pii_types_detected,
            "chatwoot_url": chatwoot_url,
        }
        try:
            async with httpx.AsyncClient(timeout=5.0) as http:
                await http.post(settings.N8N_ESCALATION_WEBHOOK_URL, json=payload)
        except Exception as exc:
            # Never crash customer handling if n8n alert webhook isn't active yet
            logger.warning("n8n escalation webhook failed: %s", exc)