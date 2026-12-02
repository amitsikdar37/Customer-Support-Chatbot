from types import SimpleNamespace
import pytest
import pytest_asyncio
import redis.asyncio as redis

from app.config import get_settings
from app.core.pipeline import run_turn
import httpx
from app.main import app

@pytest_asyncio.fixture
async def redis_conn():
    settings = get_settings()
    client = redis.from_url(settings.FASTAPI_REDIS_URL, encoding="utf-8", decode_responses=True)
    yield client
    await client.aclose()


class FakeModels:
    def __init__(self, scenario: str):
        self.scenario = scenario
        self.embed_prompts: list[str] = []
        self.generate_calls: list = []

    def embed_content(self, model, contents, config=None):
        self.embed_prompts.append(str(contents))
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.01] * 768)])

    def generate_content(self, model, contents, config=None):
        self.generate_calls.append(contents)
        usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=25)

        if self.scenario == "pii_order" and len(self.generate_calls) == 1:
            fc = SimpleNamespace(name="get_order_status", args={"order_token": "[ORDER_1]"})
            cand = SimpleNamespace(content={"role": "model", "parts": ["call_tool"]})
            return SimpleNamespace(function_calls=[fc], candidates=[cand], text="", usage_metadata=usage)

        if self.scenario == "pii_order" and len(self.generate_calls) == 2:
            return SimpleNamespace(
                function_calls=[],
                candidates=[],
                text="Your order [ORDER_1] is In Transit at Patna Sorting Hub, ETA Tomorrow, 6:00 PM.",
                usage_metadata=usage,
            )

        return SimpleNamespace(
            function_calls=[],
            candidates=[],
            text="Yes, COD is available up to ₹5,000 across 19,000+ pin codes.",
            usage_metadata=usage,
        )


class FakeGenaiClient:
    def __init__(self, scenario: str):
        self.models = FakeModels(scenario)


class SpyChatwoot:
    def __init__(self):
        self.messages: list[tuple[int, str, bool]] = []
        self.statuses: list[tuple[int, str]] = []

    async def send_message(self, conversation_id: int, content: str, private: bool = False):
        self.messages.append((conversation_id, content, private))

    async def toggle_status(self, conversation_id: int, status: str = "open"):
        self.statuses.append((conversation_id, status))


class SpyN8n:
    def __init__(self):
        self.alerts: list[dict] = []

    async def send_escalation_alert(self, **kwargs):
        self.alerts.append(kwargs)


@pytest.mark.asyncio
async def test_e2e_pii_order_strips_all_pii_and_mock_store_secrets(redis_conn, monkeypatch):
    # Ensure RAG returns a high score offline without needing real DB vector matching
    async def fake_rag(redacted_text, genai_client=None):
        genai_client.models.embed_content("gemini-embedding-001", redacted_text)
        return SimpleNamespace(chunks=[], top_score=0.80)

    monkeypatch.setattr("app.core.pipeline.retrieve_policies", fake_rag)

    fake_gemini = FakeGenaiClient("pii_order")
    spy_cw = SpyChatwoot()
    spy_n8n = SpyN8n()

    raw = "Call 9876543210, email rahul@gmail.com, PAN ABCDE1234F. Track #4821"
    result = await run_turn(
        conversation_id=501,
        raw_text=raw,
        redis_client=redis_conn,
        dry_run=False,
        genai_client=fake_gemini,
        chatwoot_client=spy_cw,
        n8n_client=spy_n8n,
        persist_audit=False,
    )

    # Assert ZERO raw PII or mock-store customer PII ever appeared in ANY outbound Gemini prompt
    all_outbound = " ".join(fake_gemini.models.embed_prompts) + " " + repr(fake_gemini.models.generate_calls)
    for forbidden in ["9876543210", "rahul@gmail.com", "ABCDE1234F", "4821", "Rahul Verma", "Boring Road"]:
        assert forbidden not in all_outbound

    assert result["disposition"] == "tool_lookup"
    assert result["pii_leaked_count"] == 0
    assert "Patna Sorting Hub" in result["bot_reply"]


@pytest.mark.asyncio
async def test_e2e_escalation_skips_gemini_pauses_bot_and_alerts_n8n(redis_conn):
    fake_gemini = FakeGenaiClient("escalation")
    spy_cw = SpyChatwoot()
    spy_n8n = SpyN8n()

    raw = "₹4,500 got deducted twice on UPI rahul@okhdfcbank! Going to consumer court."
    result = await run_turn(
        conversation_id=502,
        raw_text=raw,
        redis_client=redis_conn,
        dry_run=False,
        genai_client=fake_gemini,
        chatwoot_client=spy_cw,
        n8n_client=spy_n8n,
        persist_audit=False,
    )

    # Gemini was NEVER called
    assert len(fake_gemini.models.generate_calls) == 0
    assert len(fake_gemini.models.embed_prompts) == 0

    assert result["disposition"] == "escalated"
    assert ("502" == str(spy_cw.statuses[0][0])) and (spy_cw.statuses[0][1] == "open")
    assert len(spy_n8n.alerts) == 1
    assert "rahul@okhdfcbank" not in repr(spy_n8n.alerts)

@pytest.mark.asyncio
async def test_webhook_ignores_open_conversation_and_non_incoming_events(monkeypatch):
    called = []

    async def spy_enqueue(*args, **kwargs):
        called.append(kwargs)
        return True, None

    monkeypatch.setattr("app.routes.webhooks.enqueue_and_schedule", spy_enqueue)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Conversation is "open" (human-owned) -> MUST be ignored!
        r_open = await client.post(
            "/webhooks/chatwoot",
            json={
                "event": "message_created",
                "message_type": "incoming",
                "content": "Hello?",
                "id": 1001,
                "sender": {"type": "contact"},
                "conversation": {"id": 12, "status": "open"},
            },
        )
        assert r_open.status_code == 200
        assert r_open.json() == {"status": "ignored"}

        # 2. conversation_updated has totally different shape -> MUST NOT crash
        r_updated = await client.post(
            "/webhooks/chatwoot",
            json={"event": "conversation_updated", "id": 12, "status": "open"},
        )
        assert r_updated.status_code == 200
        assert r_updated.json() == {"status": "ignored"}

        # 3. Outgoing bot message -> MUST be ignored (no infinite loop)
        r_out = await client.post(
            "/webhooks/chatwoot",
            json={
                "event": "message_created",
                "message_type": "outgoing",
                "content": "Bot reply",
                "id": 1002,
                "sender": {"type": "agent_bot"},
                "conversation": {"id": 12, "status": "pending"},
            },
        )
        assert r_out.status_code == 200
        assert r_out.json() == {"status": "ignored"}

        # 4. Valid incoming contact message on "pending" -> MUST be accepted
        r_ok = await client.post(
            "/webhooks/chatwoot",
            json={
                "event": "message_created",
                "message_type": "incoming",
                "content": "Do you have COD?",
                "id": 1003,
                "sender": {"type": "contact"},
                "conversation": {"id": 12, "status": "pending"},
            },
        )
        assert r_ok.status_code == 200
        assert r_ok.json() == {"status": "accepted"}

    assert len(called) == 1
    assert called[0]["conversation_id"] == 12