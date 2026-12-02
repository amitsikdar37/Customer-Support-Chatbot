import httpx
from app.config import get_settings


class ChatwootClient:
    """Outbound HTTP helper for replying, writing private notes, and pausing the bot."""

    async def send_message(self, conversation_id: int, content: str, private: bool = False) -> None:
        settings = get_settings()
        if not settings.CHATWOOT_BOT_TOKEN or "replace_after" in settings.CHATWOOT_BOT_TOKEN:
            return

        url = (
            f"{settings.CHATWOOT_BASE_URL}/api/v1/accounts/"
            f"{settings.CHATWOOT_ACCOUNT_ID}/conversations/{conversation_id}/messages"
        )
        headers = {"api_access_token": settings.CHATWOOT_BOT_TOKEN}
        payload = {"content": content, "message_type": "outgoing", "private": private}

        async with httpx.AsyncClient(timeout=10.0) as http:
            resp = await http.post(url, json=payload, headers=headers)
            resp.raise_for_status()

    async def toggle_status(self, conversation_id: int, status: str = "open") -> None:
        """Flip conversation to 'open' so a human agent takes over and the bot pauses."""
        settings = get_settings()
        if not settings.CHATWOOT_BOT_TOKEN or "replace_after" in settings.CHATWOOT_BOT_TOKEN:
            return

        url = (
            f"{settings.CHATWOOT_BASE_URL}/api/v1/accounts/"
            f"{settings.CHATWOOT_ACCOUNT_ID}/conversations/{conversation_id}/toggle_status"
        )
        headers = {"api_access_token": settings.CHATWOOT_BOT_TOKEN}

        async with httpx.AsyncClient(timeout=10.0) as http:
            resp = await http.post(url, json={"status": status}, headers=headers)
            resp.raise_for_status()