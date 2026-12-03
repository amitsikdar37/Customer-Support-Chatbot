import logging
from fastapi import APIRouter, Request

from app.core.debounce import enqueue_and_schedule
from app.core.pipeline import run_turn
from app.db.redis_client import get_redis

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


async def _handle_debounced_turn(conversation_id: int, merged_text: str, turn_id: str) -> None:
    """Runs 5 seconds after the customer's last burst message."""
    try:
        await run_turn(
            conversation_id=conversation_id,
            raw_text=merged_text,
            redis_client=get_redis(),
            turn_id=turn_id,
            channel="whatsapp",
            is_simulation=False,
            dry_run=False,
        )
    except Exception:
        logger.exception("Failed processing debounced turn for conversation %s", conversation_id)


@router.post("/chatwoot")
async def chatwoot_webhook(request: Request) -> dict:
    """
    Receive Chatwoot Agent Bot / Webhook events.
    ALWAYS returns 200 OK in <100ms so Chatwoot never retries unnecessarily.
    """
    try:
        payload = await request.json()
    except Exception:
        return {"status": "ignored"}

    if not isinstance(payload, dict):
        return {"status": "ignored"}

    # Safe .get() extraction — never assumes nested fields exist
    event = payload.get("event")
    message_type = payload.get("message_type")
    is_private = bool(payload.get("private", False))

    sender = payload.get("sender") or {}
    sender_type = sender.get("type") if isinstance(sender, dict) else None

    conversation = payload.get("conversation") or {}
    conv_status = conversation.get("status") if isinstance(conversation, dict) else None
    conv_id = conversation.get("id") if isinstance(conversation, dict) else None

    # Chatwoot v4.19 sends contact_type ("lead"/"customer") on root sender for contacts
    messages = conversation.get("messages") if isinstance(conversation, dict) else None
    first_msg_sender_type = (
        messages[0].get("sender_type")
        if isinstance(messages, list) and messages and isinstance(messages[0], dict)
        else None
    )
    is_contact = (
        sender_type == "contact"
        or (isinstance(sender, dict) and "contact_type" in sender)
        or first_msg_sender_type == "Contact"
    )

    msg_id = payload.get("id")
    content = (payload.get("content") or "").strip()

    # 1. Webhook Shape Guard + Bot-Pause Invariant
    if (
        event != "message_created"
        or message_type != "incoming"
        or is_private
        or not is_contact
        or conv_status != "pending"
        or not conv_id
        or not msg_id
        or not content
    ):
        return {"status": "ignored"}

    # 2. Deduplicate + 5-second debounce buffer in Redis DB 1
    accepted, _ = await enqueue_and_schedule(
        redis_client=get_redis(),
        conversation_id=int(conv_id),
        message_id=msg_id,
        text=content,
        on_flush=_handle_debounced_turn,
    )
    return {"status": "accepted" if accepted else "ignored"}