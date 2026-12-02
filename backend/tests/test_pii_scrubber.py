import pytest
import pytest_asyncio
import redis.asyncio as redis
from app.config import get_settings
from app.core.pii_scrubber import (
    count_leaked_pii,
    resolve_from_vault,
    save_to_vault,
    scrub_text,
)


@pytest_asyncio.fixture
async def redis_conn():
    settings = get_settings()
    client = redis.from_url(settings.FASTAPI_REDIS_URL, encoding="utf-8", decode_responses=True)
    await client.delete("vault:test-turn-1")
    yield client
    await client.delete("vault:test-turn-1")
    await client.aclose()


def test_scrubs_all_indian_pii_and_order_id():
    raw = (
        "Call 9876543210 or +91-9876543210. Email rahul@gmail.com. "
        "PAN ABCDE1234F, Aadhaar 2345 6789 0123, UPI rahul@okhdfcbank, Order #4821."
    )
    res = scrub_text(raw)

    # 1. None of the real sensitive values may remain in the redacted text
    for secret in [
        "9876543210",
        "rahul@gmail.com",
        "ABCDE1234F",
        "2345 6789 0123",
        "rahul@okhdfcbank",
        "4821",
    ]:
        assert secret not in res.redacted_text

    # 2. Placeholders exist in redacted text and vault map
    assert "[PHONE_1]" in res.redacted_text
    assert "[PHONE_2]" in res.redacted_text
    assert "[EMAIL_1]" in res.redacted_text
    assert "[PAN_1]" in res.redacted_text
    assert "[AADHAAR_1]" in res.redacted_text
    assert "[UPI_1]" in res.redacted_text
    assert "[ORDER_1]" in res.redacted_text

    # 3. Order token stores clean digits ("4821") for API lookup
    assert res.vault_map["[ORDER_1]"] == "4821"
    assert res.vault_map["[UPI_1]"] == "rahul@okhdfcbank"
    assert res.pii_count == 7
    assert count_leaked_pii(res.redacted_text) == 0


@pytest.mark.asyncio
async def test_redis_vault_roundtrip_and_ttl(redis_conn):
    res = scrub_text("Check #4821 and call 9876543210")
    await save_to_vault(redis_conn, "test-turn-1", res.vault_map, ttl_seconds=600)

    resolved_order = await resolve_from_vault(redis_conn, "test-turn-1", "[ORDER_1]")
    resolved_phone = await resolve_from_vault(redis_conn, "test-turn-1", "[PHONE_1]")
    ttl = await redis_conn.ttl("vault:test-turn-1")

    assert resolved_order == "4821"
    assert resolved_phone == "9876543210"
    assert 0 < ttl <= 600