import asyncio
import pytest
import pytest_asyncio
import redis.asyncio as redis
from app.config import get_settings
from app.core.debounce import enqueue_and_schedule


@pytest_asyncio.fixture
async def redis_conn():
    """Fresh async Redis DB 1 connection per test + key cleanup."""
    settings = get_settings()
    client = redis.from_url(settings.FASTAPI_REDIS_URL, encoding="utf-8", decode_responses=True)
    # Clean only test keys used in this suite
    await client.delete("dedup:msg:m1", "dedup:msg:m2", "dedup:msg:m3", "dedup:msg:dup1")
    await client.delete("buf:conv:901", "buf:ver:901", "buf:conv:902", "buf:ver:902")
    yield client
    await client.delete("dedup:msg:m1", "dedup:msg:m2", "dedup:msg:m3", "dedup:msg:dup1")
    await client.delete("buf:conv:901", "buf:ver:901", "buf:conv:902", "buf:ver:902")
    await client.aclose()


@pytest.mark.asyncio
async def test_three_rapid_messages_merge_into_one_turn(redis_conn):
    flushed_turns: list[tuple[int, str, str]] = []

    async def fake_pipeline(conv_id: int, merged_text: str, turn_id: str) -> None:
        flushed_turns.append((conv_id, merged_text, turn_id))

    tasks = []
    # Send 3 messages rapidly (0.1s apart) with a 0.4s debounce window
    for msg_id, text in [("m1", "Hi"), ("m2", "Where is #4821?"), ("m3", "Please check")]:
        accepted, task = await enqueue_and_schedule(
            redis_conn,
            conversation_id=901,
            message_id=msg_id,
            text=text,
            on_flush=fake_pipeline,
            debounce_seconds=0.4,
        )
        assert accepted is True
        if task:
            tasks.append(task)
        await asyncio.sleep(0.1)

    await asyncio.gather(*tasks)

    assert len(flushed_turns) == 1
    conv_id, merged_text, turn_id = flushed_turns[0]
    assert conv_id == 901
    assert merged_text == "Hi\nWhere is #4821?\nPlease check"
    assert len(turn_id) == 36  # Valid UUID4 string


@pytest.mark.asyncio
async def test_duplicate_message_id_is_dropped(redis_conn):
    flushed_turns: list[tuple[int, str, str]] = []

    async def fake_pipeline(conv_id: int, merged_text: str, turn_id: str) -> None:
        flushed_turns.append((conv_id, merged_text, turn_id))

    accepted_1, task_1 = await enqueue_and_schedule(
        redis_conn, 902, "dup1", "Hello once", fake_pipeline, debounce_seconds=0.2
    )
    accepted_2, task_2 = await enqueue_and_schedule(
        redis_conn, 902, "dup1", "Hello twice", fake_pipeline, debounce_seconds=0.2
    )

    assert accepted_1 is True
    assert accepted_2 is False
    assert task_2 is None

    await task_1
    assert len(flushed_turns) == 1
    assert flushed_turns[0][1] == "Hello once"